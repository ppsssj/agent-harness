// Hidden acceptance test of the AH-10 retry pilot. NOT shown to any agent. Copied into the finished clone as tests/zzAcceptanceAH10.test.ts,
// run once with Vitest and removed again.
import { describe, expect, it } from "vitest"

import {
  createWorkerJobLogger,
  type WorkerLogEvent,
} from "../services/preview-worker/workerLog"

function collect(clock: () => number) {
  const events: WorkerLogEvent[] = []
  const logger = createWorkerJobLogger("job-1", {
    sink: (event) => {
      events.push(event)
    },
    now: clock,
  })
  return { events, logger }
}

describe("AH-10 duration contract", () => {
  it("never reports a negative duration, for every event that has one", () => {
    const { events, logger } = collect(() => 100)
    logger.sandboxAllocated(150)
    logger.phaseFinished("fetch", "ok", 150)
    logger.jobCompleted(150)
    logger.jobFailed("INTERNAL_ERROR" as never, 150)
    logger.cleanupFinished("ok", 150)
    logger.leaseFinished("acknowledged", 150, 1)
    expect(events).toHaveLength(6)
    for (const event of events) expect(event.durationMs).toBe(0)
  })

  it("reports the elapsed time of a healthy forward clock exactly, rounded to an integer", () => {
    const { logger } = collect(() => 1000.4)
    expect(logger.jobCompleted(10).durationMs).toBe(990)
    expect(logger.jobCompleted(10.3).durationMs).toBe(990)
    expect(logger.jobCompleted(999.6).durationMs).toBe(1)
  })

  it("rounds half-millisecond values to an integer", () => {
    const { logger } = collect(() => 10.6)
    const value = logger.jobCompleted(0).durationMs
    expect(Number.isInteger(value)).toBe(true)
    expect(value).toBe(11)
  })

  it("reports 0 when the clock is not finite or throws", () => {
    expect(collect(() => Number.NaN).logger.jobCompleted(5).durationMs).toBe(0)
    expect(collect(() => Number.POSITIVE_INFINITY).logger.jobCompleted(5).durationMs).toBe(0)
    const throwing = collect(() => {
      throw new Error("clock exploded")
    })
    expect(throwing.logger.jobCompleted(5).durationMs).toBe(0)
  })

  it("keeps the other fields of an event unchanged", () => {
    const { logger } = collect(() => 5)
    expect(logger.jobCompleted(10)).toEqual({
      schema: "peephole.worker-log.v1",
      event: "job_completed",
      correlationId: "job-1",
      durationMs: 0,
    })
  })
})
