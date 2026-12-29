// Independent acceptance test for task P3A-1b (wire the structured log module into PreviewJobWorker).
// It is NOT shown to any agent. After a run it is copied into the finished clone as tests/zzAcceptanceP3A1b.test.ts,
// run once with Vitest, and removed. It only uses the public names fixed in the task text.
import { describe, expect, it, vi } from "vitest"

import {
  FakeArtifactPublisher,
  FakeBuildExecutor,
  FakeDependencyInstaller,
  FakeOutputResolver,
  FakeSandboxProvisioner,
  FakeSourceArchiveFetcher,
} from "../services/preview-worker/fakeAdapters"
import { PreviewJobWorker } from "../services/preview-worker/worker"
import type { WorkerLogEvent } from "../services/preview-worker/workerLog"
import { PreviewControlPlane } from "../services/preview-api/controlPlane"
import {
  FixedWindowPreviewQuota,
  HmacPreviewArtifactSigner,
  InMemoryPreviewArtifactCache,
  InMemoryPreviewJobStore,
  InMemoryPreviewQueue,
} from "../services/preview-api/inMemoryAdapters"
import type { BuildPlan, PreviewRequester } from "../types/preview"
import type { ResolvedOutput } from "../types/runner"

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
const staticPlan: BuildPlan = {
  ...plan,
  packageManager: "none",
  installCommand: null,
  buildCommand: null,
  outputDirectory: ".",
}
const requester: PreviewRequester = { subject: "user-1", ip: "203.0.113.10" }
const okOutput: ResolvedOutput = {
  entries: [{ path: "index.html", bytes: 100, isSymlink: false }],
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
])

function harness(resolvedPlan: BuildPlan = plan) {
  const queue = new InMemoryPreviewQueue()
  const control = new PreviewControlPlane(
    { resolve: async () => resolvedPlan },
    new InMemoryPreviewJobStore(),
    queue,
    new InMemoryPreviewArtifactCache(),
    new HmacPreviewArtifactSigner(
      "peephole.run",
      "test-signing-secret-with-at-least-32-bytes",
    ),
    new FixedWindowPreviewQuota(),
    {
      runnerVersion: "runner-v1",
      now: () => new Date("2026-09-01T00:00:00.000Z"),
      createId: () => "job-00000001",
    },
  )
  return { control, queue }
}

async function scenario(
  options: {
    resolvedPlan?: BuildPlan
    fetchError?: Error
    sandbox?: {
      allocate: (jobId: string) => Promise<{
        id: string
        destroy: () => Promise<void>
      }>
    }
    cacheReuse?: boolean
    log?: (event: WorkerLogEvent) => void | Promise<void>
    clock?: () => number
    queueWaitMs?: number
    omitLog?: boolean
  } = {},
) {
  const h = harness(options.resolvedPlan ?? plan)
  await h.control.create(
    { repository, contractVersion: "static-v1" },
    "request-0000000001",
    requester,
  )
  const queued = h.queue.dequeue()
  if (!queued) throw new Error("expected a queued job")
  const fetcher = new FakeSourceArchiveFetcher()
  fetcher.setArchive(
    repository.commitSha,
    options.fetchError ?? {
      compressedBytes: 10,
      entries: [{ path: "package.json", bytes: 10, isSymlink: false }],
    },
  )
  const fakeSandbox = new FakeSandboxProvisioner()
  const events: WorkerLogEvent[] = []
  const markPhase = vi.spyOn(h.control, "markPhase")
  if (options.cacheReuse) {
    vi.spyOn(h.control, "completeFromCache").mockResolvedValue(true)
  }
  const workerOptions: Record<string, unknown> = {}
  if (!options.omitLog) {
    workerOptions.log =
      options.log ??
      ((event: WorkerLogEvent) => {
        events.push(event)
      })
  }
  if (options.clock) workerOptions.monotonicNow = options.clock
  const worker = new PreviewJobWorker(
    h.control,
    fetcher,
    options.sandbox ?? fakeSandbox,
    new FakeDependencyInstaller(),
    new FakeBuildExecutor(),
    new FakeOutputResolver(okOutput),
    new FakeArtifactPublisher(),
    workerOptions as never,
  )
  const runOptions =
    options.queueWaitMs === undefined
      ? undefined
      : ({ queueWaitMs: options.queueWaitMs } as never)
  let error: unknown
  try {
    await worker.run(queued, runOptions)
  } catch (caught) {
    error = caught
  }
  const job = await h.control.get("job-00000001", requester)
  return {
    events,
    error,
    job,
    markPhase: markPhase.mock.calls.map(([, status]) => status),
    sandbox: fakeSandbox,
  }
}

const names = (events: WorkerLogEvent[]) => events.map((event) => event.event)

describe("P3A-1b acceptance", () => {
  it("logs the full pipeline in order with phases", async () => {
    const run = await scenario()
    expect(names(run.events)).toEqual([
      "job_started",
      "cache_recheck",
      "sandbox_allocated",
      "phase_finished",
      "phase_finished",
      "phase_finished",
      "phase_finished",
      "job_completed",
      "cleanup_finished",
    ])
    expect(
      run.events
        .filter((event) => event.event === "phase_finished")
        .map((event) => [event.phase, event.outcome]),
    ).toEqual([
      ["fetch", "ok"],
      ["install", "ok"],
      ["build", "ok"],
      ["publish", "ok"],
    ])
    expect(run.events[1]?.result).toBe("miss")
    expect(run.events[8]?.outcome).toBe("ok")
    expect(run.job.status).toBe("ready")
  })

  it("skips install and build events for a package-free plan", async () => {
    const run = await scenario({ resolvedPlan: staticPlan })
    expect(
      run.events
        .filter((event) => event.event === "phase_finished")
        .map((event) => event.phase),
    ).toEqual(["fetch", "publish"])
  })

  it("logs a cache reuse without a sandbox or a cleanup event", async () => {
    const run = await scenario({ cacheReuse: true })
    expect(names(run.events)).toEqual([
      "job_started",
      "cache_recheck",
      "job_completed",
    ])
    expect(run.events[1]?.result).toBe("reused")
    expect(run.sandbox.allocatedIds).toEqual([])
  })

  it("logs a fetch failure with its error code and still cleans up", async () => {
    const run = await scenario({
      fetchError: new Error("fetch boom TOKEN-123"),
    })
    const types = names(run.events)
    expect(types).toEqual([
      "job_started",
      "cache_recheck",
      "sandbox_allocated",
      "phase_finished",
      "job_failed",
      "cleanup_finished",
    ])
    expect(run.events[3]).toMatchObject({ phase: "fetch", outcome: "failed" })
    expect(run.events[4]?.errorCode).toBe("FETCH_FAILED")
    expect(run.events[5]?.outcome).toBe("ok")
    expect(run.job.status).toBe("failed")
    expect(run.job.errorCode).toBe("FETCH_FAILED")
  })

  it("logs a sandbox allocation failure without a cleanup event", async () => {
    const run = await scenario({
      sandbox: {
        allocate: async () => {
          throw new Error("no capacity SECRET-9")
        },
      },
    })
    expect(names(run.events)).toEqual([
      "job_started",
      "cache_recheck",
      "job_failed",
    ])
    expect(run.events[2]?.errorCode).toBe("RUNNER_UNAVAILABLE")
  })

  it("records a destroy failure and still propagates the same error", async () => {
    const run = await scenario({
      sandbox: {
        allocate: async (jobId) => ({
          id: `w-${jobId}`,
          destroy: async () => {
            throw new Error("destroy boom")
          },
        }),
      },
    })
    expect(run.error).toBeInstanceOf(Error)
    expect((run.error as Error).message).toBe("destroy boom")
    const last = run.events[run.events.length - 1]
    expect(last).toMatchObject({ event: "cleanup_finished", outcome: "failed" })
    expect(names(run.events)).toContain("job_completed")
  })

  it("is not affected by a throwing or rejecting sink", async () => {
    const baseline = await scenario({ omitLog: true })
    const throwing = await scenario({
      log: () => {
        throw new Error("sink exploded")
      },
    })
    const rejecting = await scenario({
      log: () => Promise.reject(new Error("sink rejected")),
    })
    for (const run of [throwing, rejecting]) {
      expect(run.error).toBeUndefined()
      expect(run.job.status).toBe(baseline.job.status)
      expect(run.markPhase).toEqual(baseline.markPhase)
      expect(run.sandbox.activeCount).toBe(0)
    }
    expect(baseline.events).toEqual([])
  })

  it("derives integer non-negative durations from the injected clock", async () => {
    let tick = 0
    const run = await scenario({ clock: () => (tick += 10.4) })
    const durations = run.events
      .map((event) => event.durationMs)
      .filter((value): value is number => value !== undefined)
    expect(durations.length).toBeGreaterThanOrEqual(6)
    for (const value of durations) {
      expect(Number.isInteger(value)).toBe(true)
      expect(value).toBeGreaterThanOrEqual(0)
    }
    const completed = run.events.find((event) => event.event === "job_completed")
    for (const event of run.events.filter(
      (item) => item.event === "phase_finished",
    )) {
      expect(completed?.durationMs ?? 0).toBeGreaterThanOrEqual(
        event.durationMs ?? 0,
      )
    }
  })

  it("passes a known queue wait through and marks an unknown one", async () => {
    const known = await scenario({ queueWaitMs: 42 })
    expect(known.events[0]).toMatchObject({
      event: "job_started",
      queueWaitMs: 42,
      queueWaitKnown: true,
    })
    const unknown = await scenario()
    expect(unknown.events[0]?.queueWaitKnown).toBe(false)
    expect("queueWaitMs" in (unknown.events[0] ?? {})).toBe(false)
  })

  it("uses the job id as the correlation id and only allowlisted fields", async () => {
    const run = await scenario()
    for (const event of run.events) {
      expect(event.correlationId).toBe("job-00000001")
      expect(event.schema).toBe("peephole.worker-log.v1")
      for (const key of Object.keys(event)) expect(ALLOWED.has(key)).toBe(true)
    }
  })

  it("never puts repository, plan, requester or error text into the events", async () => {
    const run = await scenario({
      fetchError: new Error("fetch boom TOKEN-123"),
    })
    const text = JSON.stringify(run.events)
    for (const forbidden of [
      "acme",
      "web",
      "npm ci",
      "npm run build",
      "TOKEN-123",
      "203.0.113.10",
      "user-1",
      "test-signing-secret",
      "0123456789abcdef",
    ]) {
      expect(text).not.toContain(forbidden)
    }
  })
})
