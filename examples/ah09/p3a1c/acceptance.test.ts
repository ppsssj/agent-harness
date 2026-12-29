// Independent acceptance test for task P3A-1c (lease lifecycle events in PreviewWorkerLoop). NOT shown to any agent.
// After a run it is copied into the finished clone as tests/zzAcceptanceP3A1c.test.ts, run once with Vitest and removed.
// It uses only the names fixed in the task text.
import { describe, expect, it } from "vitest"

import { PreviewWorkerLoop } from "../services/preview-worker/workerLoop"
import {
  createWorkerJobLogger,
  type WorkerLogEvent,
} from "../services/preview-worker/workerLog"
import type { BuildPlan, QueuedPreviewJob } from "../types/preview"

const repository = {
  repositoryId: 1,
  owner: "acme",
  name: "web",
  commitSha: "0123456789abcdef0123456789abcdef01234567",
}
const plan: BuildPlan = {
  contractVersion: "static-v1",
  repository,
  sourceRoot: ".",
  packageManager: "npm",
  installCommand: "npm ci",
  buildCommand: "npm run build",
  outputDirectory: "dist",
}
const queuedJob: QueuedPreviewJob = {
  jobId: "job-1",
  repository,
  plan,
  cacheKey: "cache-1",
}
const ALLOWED = new Set([
  "schema",
  "event",
  "correlationId",
  "queueWaitMs",
  "queueWaitKnown",
  "result",
  "phase",
  "outcome",
  "durationMs",
  "errorCode",
  "attempt",
  "recovered",
  "abandon",
  "renewOutcome",
  "leaseOutcome",
])

class FakeQueue {
  leases: Array<{ job: QueuedPreviewJob; attempts: number } | null> = []
  renewResults: Array<boolean | Error> = []
  ackResult = true
  releaseResult: boolean | Error = true
  acknowledgements: unknown[][] = []
  releases: unknown[][] = []
  renews: unknown[][] = []
  leaseCalls: unknown[][] = []

  async lease(...args: unknown[]) {
    this.leaseCalls.push(args)
    return this.leases.shift() ?? null
  }

  async renew(...args: unknown[]) {
    this.renews.push(args)
    const next = this.renewResults.shift()
    if (next instanceof Error) throw next
    return next ?? true
  }

  async acknowledge(...args: unknown[]) {
    this.acknowledgements.push(args)
    return this.ackResult
  }

  async release(...args: unknown[]) {
    this.releases.push(args)
    if (this.releaseResult instanceof Error) throw this.releaseResult
    return this.releaseResult
  }
}

interface Drive {
  attempts?: number
  maxAttempts?: number
  leaseMs?: number
  run?: (job: QueuedPreviewJob, options: { signal: AbortSignal }) => Promise<void>
  ack?: boolean
  release?: boolean | Error
  renew?: Array<boolean | Error>
  log?: (event: WorkerLogEvent) => unknown
  clock?: () => number
  noLog?: boolean
  empty?: boolean
}

async function drive(options: Drive = {}) {
  const queue = new FakeQueue()
  if (!options.empty)
    queue.leases.push({ job: queuedJob, attempts: options.attempts ?? 1 })
  if (options.ack !== undefined) queue.ackResult = options.ack
  if (options.release !== undefined) queue.releaseResult = options.release
  queue.renewResults = [...(options.renew ?? [])]
  const events: WorkerLogEvent[] = []
  const errors: unknown[] = []
  const loopOptions: Record<string, unknown> = {
    workerId: "worker-1",
    leaseMs: options.leaseMs ?? 210_000,
    maxAttempts: options.maxAttempts ?? 3,
    retryDelayMs: 7_000,
    now: () => new Date("2026-09-02T00:00:00.000Z"),
    onError: (error: unknown) => {
      errors.push(error)
    },
  }
  if (!options.noLog)
    loopOptions.log =
      options.log ??
      ((event: WorkerLogEvent) => {
        events.push(event)
      })
  if (options.clock) loopOptions.monotonicNow = options.clock
  const loop = new PreviewWorkerLoop(
    queue as never,
    { run: (options.run ?? (async () => undefined)) as never },
    loopOptions as never,
  )
  let result: unknown
  let error: unknown
  try {
    result = await loop.runOnce()
  } catch (caught) {
    error = caught
  }
  return { events, errors, queue, result, error }
}

const observable = (run: Awaited<ReturnType<typeof drive>>) => ({
  result: run.result,
  error: run.error instanceof Error ? run.error.message : run.error,
  acknowledgements: run.queue.acknowledgements,
  releases: run.queue.releases,
  errors: run.errors.map((e) => (e instanceof Error ? e.message : e)),
})
const failing = (message: string) => async () => {
  throw new Error(message)
}
const types = (events: WorkerLogEvent[]) => events.map((e) => e.event)

describe("P3A-1c acceptance", () => {
  it("logs acquisition and acknowledgement of one lease", async () => {
    const run = await drive()
    expect(run.result).toBe(true)
    expect(types(run.events)).toEqual(["lease_acquired", "lease_finished"])
    expect(run.events[0]).toMatchObject({
      schema: "peephole.worker-log.v1",
      correlationId: "job-1",
      attempt: 1,
      recovered: false,
      abandon: false,
    })
    expect(run.events[1]).toMatchObject({
      correlationId: "job-1",
      attempt: 1,
      leaseOutcome: "acknowledged",
    })
    const duration = run.events[1]?.durationMs
    expect(Number.isInteger(duration)).toBe(true)
    expect(duration).toBeGreaterThanOrEqual(0)
  })

  it("flags a recovered and an abandoned attempt", async () => {
    const recovered = await drive({ attempts: 2 })
    expect(recovered.events[0]).toMatchObject({
      attempt: 2,
      recovered: true,
      abandon: false,
    })
    const abandoned = await drive({ attempts: 4, maxAttempts: 3 })
    expect(abandoned.events[0]).toMatchObject({
      attempt: 4,
      recovered: true,
      abandon: true,
    })
  })

  it("logs a failed run as released and rethrows the same error", async () => {
    const failure = new Error("worker process exited")
    const run = await drive({
      run: async () => {
        throw failure
      },
    })
    expect(run.error).toBe(failure)
    expect(types(run.events)).toEqual(["lease_acquired", "lease_finished"])
    expect(run.events[1]?.leaseOutcome).toBe("released")
    const baseline = await drive({ noLog: true, run: failing("worker process exited") })
    expect(run.queue.releases).toEqual(baseline.queue.releases)
    expect(run.queue.acknowledgements).toEqual([])
  })

  it("distinguishes a lost release from a failed release", async () => {
    const lost = await drive({ run: failing("boom"), release: false })
    expect(lost.events[1]?.leaseOutcome).toBe("release_lost")
    const rejection = new Error("release rejected")
    const broken = await drive({ run: failing("boom"), release: rejection })
    expect(broken.events[1]?.leaseOutcome).toBe("release_failed")
    expect(broken.errors).toContain(rejection)
    expect((broken.error as Error).message).toBe("boom")
  })

  it("distinguishes a lost acknowledgement", async () => {
    const run = await drive({ ack: false })
    expect(run.result).toBe(true)
    expect(run.events[1]?.leaseOutcome).toBe("acknowledge_lost")
    expect(types(run.events).filter((t) => t === "lease_finished")).toHaveLength(1)
  })

  it("logs each renewal outcome", async () => {
    const ok = await drive({
      leaseMs: 1_000,
      run: () => new Promise((resolve) => setTimeout(resolve, 800)),
    })
    const renewed = ok.events.filter((e) => e.event === "lease_renewed")
    expect(renewed.length).toBeGreaterThanOrEqual(2)
    for (const event of renewed) {
      expect(event).toMatchObject({ renewOutcome: "ok", attempt: 1, correlationId: "job-1" })
    }
    let aborted = false
    const lost = await drive({
      leaseMs: 1_000,
      renew: [false],
      run: (_job, { signal }) =>
        new Promise((resolve) => {
          signal.addEventListener("abort", () => {
            aborted = true
            resolve()
          })
          setTimeout(resolve, 1_500)
        }),
    })
    expect(aborted).toBe(true)
    expect(lost.events.find((e) => e.event === "lease_renewed")?.renewOutcome).toBe("lost")
    const crash = new Error("database down")
    const broken = await drive({
      leaseMs: 1_000,
      renew: [crash],
      run: (_job, { signal }) =>
        new Promise((resolve) => {
          signal.addEventListener("abort", () => resolve())
          setTimeout(resolve, 1_500)
        }),
    })
    expect(broken.events.find((e) => e.event === "lease_renewed")?.renewOutcome).toBe("error")
    expect(broken.errors).toContain(crash)
  })

  it("emits nothing without a lease or without a log option", async () => {
    const empty = await drive({ empty: true })
    expect(empty.result).toBe(false)
    expect(empty.events).toEqual([])
    const silent = await drive({ noLog: true })
    expect(silent.events).toEqual([])
    expect(silent.queue.acknowledgements).toHaveLength(1)
  })

  it("is not changed by a throwing or rejecting sink", async () => {
    for (const scenario of [
      { run: undefined, release: undefined },
      { run: failing("boom"), release: undefined },
      { run: failing("boom"), release: false },
    ]) {
      const baseline = await drive({ noLog: true, ...scenario })
      const throwing = await drive({
        ...scenario,
        log: () => {
          throw new Error("sink exploded")
        },
      })
      const rejecting = await drive({
        ...scenario,
        log: () => Promise.reject(new Error("sink rejected")),
      })
      expect(observable(throwing)).toEqual(observable(baseline))
      expect(observable(rejecting)).toEqual(observable(baseline))
    }
  })

  it("is not changed by a throwing clock", async () => {
    for (const scenario of [{ run: undefined }, { run: failing("boom") }]) {
      const baseline = await drive({ noLog: true, ...scenario })
      const always = await drive({
        ...scenario,
        clock: () => {
          throw new Error("clock exploded")
        },
      })
      let calls = 0
      const later = await drive({
        ...scenario,
        clock: () => {
          calls += 1
          if (calls > 1) throw new Error("clock exploded later")
          return calls
        },
      })
      expect(observable(always)).toEqual(observable(baseline))
      expect(observable(later)).toEqual(observable(baseline))
      expect(types(always.events)).toEqual(["lease_acquired", "lease_finished"])
    }
  })

  it("never raises an unhandled rejection from a rejecting sink", async () => {
    const unhandled: unknown[] = []
    const record = (reason: unknown) => {
      unhandled.push(reason)
    }
    process.on("unhandledRejection", record)
    try {
      await drive({ log: () => Promise.reject(new Error("sink rejected")) })
      await new Promise((resolve) => setTimeout(resolve, 20))
      expect(unhandled).toEqual([])
    } finally {
      process.off("unhandledRejection", record)
    }
  })

  it("takes durations from the injected clock", async () => {
    let tick = 0
    const run = await drive({ clock: () => (tick += 10.4) })
    const finished = run.events.find((e) => e.event === "lease_finished")
    expect(Number.isInteger(finished?.durationMs)).toBe(true)
    expect(finished?.durationMs).toBeGreaterThan(0)
  })

  it("carries only allowlisted fields and no worker id or job content", async () => {
    const run = await drive({ attempts: 2, run: failing("secret-token-xyz"), release: false })
    for (const event of run.events) {
      for (const key of Object.keys(event)) expect(ALLOWED.has(key)).toBe(true)
    }
    const text = JSON.stringify(run.events)
    for (const forbidden of ["worker-1", "acme", "web", "npm", "cache-1", "secret-token-xyz", "0123456789abcdef"]) {
      expect(text).not.toContain(forbidden)
    }
  })

  it("makes the logger itself safe against a failing clock and bad attempts", () => {
    const events: WorkerLogEvent[] = []
    const logger = createWorkerJobLogger("job-1", {
      sink: (event) => {
        events.push(event)
      },
      now: () => {
        throw new Error("clock exploded")
      },
    })
    expect(() => {
      logger.leaseAcquired(1, false, false)
      logger.leaseRenewed("ok", 1)
      logger.leaseFinished("acknowledged", logger.now(), 1)
      logger.jobStarted(5)
      logger.jobCompleted(0)
    }).not.toThrow()
    expect(typeof logger.now()).toBe("number")
    expect(Number.isFinite(logger.now())).toBe(true)
    expect(events.find((e) => e.event === "lease_finished")?.durationMs).toBe(0)
    const odd = createWorkerJobLogger("job-1", { now: () => Number.NaN })
    expect(odd.leaseFinished("released", 5, 2).durationMs).toBe(0)
    const bad = createWorkerJobLogger("job-1", {})
    expect("attempt" in bad.leaseAcquired(0, false, false)).toBe(false)
    expect("attempt" in bad.leaseAcquired(1.5, false, false)).toBe(false)
    expect(bad.leaseAcquired(3, true, false).attempt).toBe(3)
  })
})
