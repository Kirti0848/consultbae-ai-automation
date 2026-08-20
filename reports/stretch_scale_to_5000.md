# Task 5 — Launching the audio app to 5,000 gig workers over a weekend

## What breaks first
1. **The SQLite file itself.** SQLite locks the whole file on write. With
   thousands of workers uploading concurrently, writes will serialize and
   requests will start timing out well before 5,000 users — this is the
   first thing that breaks, probably within the first few hundred
   concurrent submissions.
2. **The Flask dev server.** `app.run(debug=True)` is single-process,
   single-threaded by default — it cannot handle concurrent uploads at all.
3. **Local disk storage for audio files.** Recordings saved to
   `static/audio/` on one machine's disk will fill it up, and if the app
   ever needs to run on more than one instance (for the traffic spike),
   each instance sees a different, incomplete set of files.
4. **No upload size/type limits.** A bad recording, a huge file, or a
   malicious upload can currently take down a worker process or fill disk.
5. **Duplicate submissions.** Nothing currently stops the same worker from
   submitting 5 times if their connection drops mid-upload and they retry.

## What I'd change before launch
- **Database:** move from SQLite to Postgres (managed, e.g. RDS/Supabase),
  which handles concurrent writes properly.
- **App server:** run behind gunicorn/uwsgi with multiple workers, behind
  a load balancer, with `debug=False`.
- **Storage:** upload audio directly to S3/GCS (presigned URLs from the
  browser) instead of routing large files through the app server — this
  alone removes most of the load-related failure modes.
- **Audio analysis:** move duration/sample-rate/bitrate/loudness
  extraction off the request path into an async job queue (e.g.
  Celery/RQ/SQS) so a slow ffmpeg pass on one file doesn't block others.
- **Idempotency:** generate a client-side submission ID (or hash the audio
  content) so retried uploads dedupe instead of creating repeat rows.
- **Rate limiting & validation:** cap file size/duration, restrict
  accepted mime types, and rate-limit per phone number.
- **Duplicates across workers:** the phone-number match logic from Task 1
  needs to run as a background dedupe pass, not synchronously on every
  submission, or it becomes another bottleneck at scale.

## Cost
At 5,000 submissions averaging ~1MB each (a short voice clip), that's
~5GB of storage for the weekend — trivial on S3. The bigger cost driver is
compute for audio analysis (ffmpeg/librosa) if done synchronously per
request; moving it to a queue keeps the web tier small and cheap, and lets
the worker pool scale independently and only when there's a backlog.

## Failure handling
Assume some fraction of uploads will fail mid-transfer on mobile networks.
The app should confirm success explicitly to the user (not just "form
submitted") and let them retry safely (see idempotency above), rather than
leaving them unsure whether their submission went through.
