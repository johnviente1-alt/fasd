# Remotion Bundle Runner

Generic parallel GitHub Actions worker for rendering pre-built Remotion bundles (`render.yml` and `qa_frames.yml`).

- Accepts a pre-bundled static archive (`bundle.tar.gz`) + manifest (`job.json`) via an ephemeral GitHub Release tag (`job_tag`).
- Renders shards in parallel using `@remotion/renderer`.
- Automatically deletes the ephemeral release and git tag when the workflow finishes (`cleanup` job).
