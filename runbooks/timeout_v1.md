# Inference timeout
Check the worker trace for a deadline exceeded error and a matching missing prediction. A slow response above 100 milliseconds routes the request to manual review.
Propose routing to a fixture worker after checking the trace and ruling out a cutoff change. Never invent a score for a failed inference.
