Job queue. Add one file per job, named so it sorts in time order, e.g.
  20261209-0705-highland-house-upload.yaml
containing:
  args: [upload, highland-house, --force]
The server runs every new file once, oldest name first. The status report is
/Videos/drafts/status/status-<file name without .yaml>.txt on ImageKit.
Never edit or reuse a file name; add a new file instead. (request.yaml still works too.)
