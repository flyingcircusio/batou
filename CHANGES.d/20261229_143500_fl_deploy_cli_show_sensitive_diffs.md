- Add a new `--show-sensitive-diffs` option to `batou deploy` to show diffs that
  would otherwise be masked because they contain sensitive data. This covers
  diffs hidden automatically (because their content shares words with secret
  values) as well as files explicitly marked with `sensitive_data=True`.
  DANGER: use with care, this may disclose secrets in your terminal and logs.
