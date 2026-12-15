# When should an inspection spike trigger intervention?

**User** — A support engineer on a simulated electronics inspection line sees the manual review queue growing. The engineer needs to decide whether to request new images, investigate slow inference, propose restoring a threshold, or escalate for missing evidence. A second operator needs to reconstruct that decision.

## What the engineer needs

Start with a timeline of throughput, review rate and timeouts. For a spike, compare image sharpness and confidence with a healthy interval, check request traces, and inspect the threshold history. If the images stayed sharp and inference stayed fast, replay the same scores against the prior threshold. Show how many decisions would change. If the old threshold is unknown, identify the missing record and escalate.

Only an operator may approve a change. A separate controller applies it once to the simulator and checks three fresh eligible windows. Keep the incident open if the queue stays elevated. A component label describes identity alone. It cannot establish a defect or a service fault.

## Two alternatives

| Approach | Benefit | Failure to watch for |
|---|---|---|
| Fixed rules over telemetry | Cheap, deterministic and easy to audit. Use as the first working baseline. | A review spike alone cannot distinguish blur from a threshold change. Rules need explicit handling for missing signals. |
| A language model given one incident summary | Can explain several signals in plain language at a predictable input cost. | An omitted configuration event cannot be recovered from the summary. A plausible explanation can lack supporting evidence. |

Compare both with a later investigator that can request individual records through read-only tools. Retain the simplest method that meets the evidence and safety requirements. Reject automatic rollback based on queue depth because it can change a healthy threshold during a camera fault.

## How to judge the result

Measure component classification separately using macro-F1, per-class recall, automatic coverage and errors under blur. For incident response, measure diagnoses on held-out shifts, unnecessary interventions on healthy shifts, unsupported claims, latency and cost. Every citation must resolve within the incident cutoff. Abstention is appropriate when decisive evidence is missing. These are evaluation goals. The [data audit](DATA_AUDIT.md) establishes what the first vision experiment can support.
