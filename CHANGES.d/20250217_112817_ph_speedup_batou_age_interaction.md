- Rewrite secret handling internals to improve de- and encrypting perfomance

  Secrets are now de- and encrypted in-process using `pyrage` (Python bindings to the rage age implementation); the `age` CLI is no longer needed.

  Recipients now support age (x25519) public keys (`age1...`) and
  age identity files (`AGE-SECRET-KEY-...`) can be used for decryption.

  `ssh-rsa` recipients larger than *4096* bits are no longer supported.
