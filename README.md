# CI workflows
Public workflow examples and a paired private source fixture. The standard runner check uses GitHub-hosted Windows and Ubuntu. The encrypted build is deliberately limited to the paired test repository, manually dispatched by the repository owner on main.

## Security
- One repository-specific read-only SSH deploy key; never a broad personal access token.
- Strict SSH host-key verification and no fork/pull-request triggers. No GitHub token permissions.
- Clone and build output are redirected to a temporary local file. Only an authenticated encrypted CMS archive is uploaded; never the source, raw output or plaintext build logs.
- The public recipient certificate encrypts with AES-256-GCM and RSA-OAEP. The recipient's private decryption key is kept off GitHub.
- Public workflow metadata and encrypted artifacts remain public. Any person who can edit and run the workflow can access its secrets; only trusted owners may do so. The runner executes trusted private code in plaintext in memory/on ephemeral disk; this is not end-to-end source encryption.
- Use only for projects associated with this workflow repository and consistent with GitHub Actions terms. Never add blanket private-repository credentials.

Decrypt locally (requires the separate recipient certificate and private key):

```sh
openssl cms -decrypt -binary -inform DER -in private-ci-result.cms -recip result-recipient.pem -inkey result-private.pem -out result.tgz
tar -tzf result.tgz
```

No deployment or signing secrets are required for this proof.
