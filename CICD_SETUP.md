# EC2 deployment

DocMind uses one backend container with persistent SQLite and ChromaDB storage. Caddy serves the frontend over HTTPS and proxies the API on the same hostname. Keep the backend at one process and one replica because document retention and indexing are coordinated in that process.

## Before deploying

1. Rotate the SSH key previously tracked in Git. Install the replacement public key on EC2, revoke the old public key wherever it was authorized, and update the GitHub secret. Rotate any admin key used with the old deployment scripts.
2. Point a DNS hostname at the instance. Allow inbound TCP 80 and 443 for HTTPS and certificate issuance. Keep SSH access restricted to the deployment path. Remove public ingress rules for ports 3000 and 8080 after HTTPS is verified.
3. Install Docker Engine and the Docker Compose plugin on the instance. Keep the checkout at `/home/ubuntu/DocMind-AI` with access to fetch from GitHub.
4. Use the same Clerk instance for both settings below. Add the HTTPS DocMind origin to the Clerk production configuration.

| GitHub configuration | Values |
| --- | --- |
| Secrets | `EC2_HOST`, `EC2_SSH_KEY`, `EC2_KNOWN_HOSTS`, `GROQ_API_KEY`, `ADMIN_API_KEY` |
| Variables | `DOCMIND_DOMAIN`, `CLERK_ISSUER`, `VITE_CLERK_PUBLISHABLE_KEY` |

`EC2_KNOWN_HOSTS` is the SSH host key entry verified through a trusted channel. `DOCMIND_DOMAIN` is a hostname without a scheme. `CLERK_ISSUER` is the HTTPS URL of the Clerk instance, with no path. The admin API key should be a high-entropy secret.

## Deploy and verify

The GitHub workflow runs on pushes to `main` and can also be dispatched manually. It builds both images on EC2, starts Compose, and checks the public HTTPS frontend and API readiness through Caddy.

For a manual EC2 deployment, place the required Compose settings from [.env.example](.env.example) in `/home/ubuntu/.docmind.env` with permissions `0600`. From the checkout, run `bash scripts/deploy-ec2.sh /home/ubuntu/.docmind.env`. Check a running deployment with `bash scripts/check-status.sh docs.example.com`.

On the first rollout, the script copies the old SQLite database out of a running legacy backend container if the mounted volume does not already have a database. It stops the two legacy containers and preserves them. Sessions created before Clerk ownership enforcement have no verified account owner. Users should re-upload those documents after the rollout. Legacy records remain subject to the 30-day session expiry. Collections already orphaned by the old implementation require a separate review before removal.

## Local development

Copy `.env.example` to `backend/.env` and set `CLERK_ISSUER`, `CLERK_AUTHORIZED_PARTIES=http://localhost:5173` and `GROQ_API_KEY`. Keep the local storage paths from the example. Set `VITE_CLERK_PUBLISHABLE_KEY` in `frontend/.env.local` from the same Clerk instance. Run the backend on port 8000 and use the frontend Vite dev server on port 5173. Set `ADMIN_API_KEY` to use the admin endpoints or readiness check.
