# Documentation for batou secrets with age.

Using batou with age as a secrets backend works similar to using batou with
gpg as before. The encryption method is encoded in the file names: the
secrets configuration is stored as `secrets.cfg.gpg` (GPG) or
`secrets.cfg.age` (age), and additional secret files as `secret-<name>.gpg`
resp. `secret-<name>.age`.

Secrets are de- and encrypted in-process using the rage library (via the
`pyrage` Python bindings) - no external `age` CLI needs to be installed.

You also should set some environment variables to make sure that age is configured
to use the correct keys.

## secrets.cfg.* file

In the secrets.cfg.* file, the `[batou]` section has a new key `secret_provider`.
If that key is not set, batou will use the file extension of the secret file
to determine the secret provider. If the key is set, on saving the secret provider
will be chosen based on the value of the key.

It looks like this:

```ini
[batou]
members =
    https://github.com/user1.keys,
    https://github.com/user2.keys
secret_provider = age
```

You can see that using the `age` secret provider allows us to specify keys from
https sources. This is because age accepts ssh public keys as encryption recipients.

We accept ssh public keys (beginning with `ssh-`) as well as age public keys
(beginning with `age1`), or `http(s)://` urls to ssh public-key files.

Note that ssh-rsa keys larger than 4096 bits are not supported as recipients,
since the rage library cannot encrypt to them.

GPG is still supported as before.

On saving a file with changes, the `secret_provider` key will be added to the
secrets.cfg file. If you do not change the file, the file will not even be re-encrypted.

Coming from a pre-2.4 project? `./batou migrate` renames your secrets files -- see
:doc:`the upgrade notes </upgrading>`. To switch an existing project to age, set
`secret_provider = age` as described above.

## New environment variables

Age needs to know which secret key to use for decryption. Set the `BATOU_AGE_IDENTITIES`
key to your ssh private key file or an age identity file (`AGE-SECRET-KEY-...`),
or a comma separated list of key files to try to use for decryption.

By default, batou will use the search order of ssh
(~/.ssh/id_rsa, ~/.ssh/id_ecdsa, ~/.ssh/id_ecdsa_sk,
~/.ssh/id_ed25519, ~/.ssh/id_ed25519_sk and ~/.ssh/id_dsa).

You can run this in your shell or add it to your `.bashrc` or `.zshrc` file:

```bash
export BATOU_AGE_IDENTITIES=$HOME/.ssh/id_ed25519
```

## SSH Key decryption using 1password integration

If your ssh key is encrypted, you can use the `BATOU_AGE_IDENTITY_PASSPHRASE` environment
variable to provide a 1password reference url to your ssh key passphrase.

```bash
export BATOU_AGE_IDENTITY_PASSPHRASE="op://<vault>/<item>[/<section>]/<field>"
```

You can find the secret reference url in the 1password 8 app, by right clicking on the
arrow next to the password field and selecting "Copy Secret Reference". Follow the
[1password documentation](https://www.1password.dev/cli/secret-references/#step-1-get-secret-references) for more information.

You need to set up the 1password cli to use the `op` command. See the
[1password cli documentation](https://www.1password.dev/cli/get-started).

If you do not set the `BATOU_AGE_IDENTITY_PASSPHRASE` environment variable, you will
be prompted for the passphrase on every run of batou that uses age.
