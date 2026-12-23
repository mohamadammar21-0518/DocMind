# DocMind

DocMind is a workspace for reading and asking questions about PDFs. Upload documents, get streaming answers with file and page citations, and turn the same source material into summaries and study notes. The Evaluation tab uses RAGAS to measure how well answers are grounded in the retrieved passages.

[Open DocMind](https://3.26.155.209)

## Start with the code

- [Retrieval and answer generation](backend/rag_core.py) combines vector and BM25 search before streaming an answer with citations.
- [Evaluation coverage](backend/tests/test_ragas_evaluation.py) checks that the evaluation uses the passages supplied for the answer.

## Using DocMind

1. Sign in and select **Upload a PDF to begin** in Chat, or choose files from the sidebar.
2. Confirm the upload and wait for indexing. You can upload up to 10 PDFs, each up to 15 MB.
3. Pick a starter question or type your own. Use the citations to check the source passages.
4. Open **Summary** or **Study Notes** to generate a separate view of the material. Use **Evaluation** to test the retrieval and answer pipeline with your own questions.

DocMind extracts existing PDF text. Scanned PDFs need a searchable text layer before they can be indexed.

## Run locally on Windows

You’ll need Python 3.11, Node.js, Bun, a Groq API key, and a Clerk development instance.

From the repository root in PowerShell, install the dependencies.

```powershell
python -m venv backend/.venv
& backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
Push-Location frontend
bun install --frozen-lockfile
Pop-Location
```

Copy [`.env.example`](.env.example) to `backend/.env` and configure these values.

| Variable | Value |
| --- | --- |
| `GROQ_API_KEY` | Your Groq API key. Keep it in the backend environment. |
| `CLERK_ISSUER` | The issuer URL for your Clerk development instance. |
| `CLERK_AUTHORIZED_PARTIES` | An origin list that includes `http://127.0.0.1:5173`. |
| `DATABASE_URL` and `CHROMA_PERSIST_DIR` | Storage paths. The example stores SQLite and Chroma data in the backend directory. |

Set `VITE_CLERK_PUBLISHABLE_KEY` in `frontend/.env.local` using the publishable key from the same Clerk instance. Then start the app.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-local.ps1
```

Open [DocMind](http://127.0.0.1:5173). The launcher builds the React frontend and serves it alongside the FastAPI backend from one origin. [Readiness](http://127.0.0.1:5173/api/ready) checks required settings and storage connectivity. Press **Ctrl+C** to stop the launcher.

## How it works

```mermaid
flowchart LR
    PDF[PDF upload] --> Text[Extract, split, and index text]
    Text --> Index[(Chroma)]
    Question[Chat question] --> Retrieve[Vector search and BM25]
    Index --> Retrieve
    Retrieve --> Rank[Reciprocal rank fusion]
    Rank --> Model[Groq]
    Model --> Reply[Streaming answer with citations]
```

The frontend uses React, Vite, and Framer Motion. FastAPI handles the API, Clerk provides sign-in, and SQLite stores session metadata. Retrieval combines vector and keyword rankings. The top passages feed both the answer and its citations.

## RAGAS evaluation

Evaluation starts with one editable question and accepts up to eight questions, one per line. DocMind generates a fresh answer for each question and scores it against the passages used to answer.

| Metric | What it measures |
| --- | --- |
| Faithfulness | Whether the retrieved passages support the claims in the answer. |
| Answer relevancy | How directly the answer addresses the question. |
| Context precision | Whether useful passages rank near the top of the retrieved context. |

Start with one question to check the pipeline quickly. Add more questions to compare performance across different parts of a document.

## CI and EC2 deployment

[DocMind CI](.github/workflows/ci.yml) builds the Linux application image and runs the backend tests on pushes to `main`. Once the EC2 timer is enabled, it checks for a passing run, builds that commit, and verifies the replacement container. A failed readiness check restores the previous container. Caddy serves the app over HTTPS, and a Docker volume persists SQLite and Chroma data across deployments.

Follow the [one-time EC2 setup and deployment guide](CICD_SETUP.md#automatic-ec2-deployment) to enable automatic deployment and check release logs.
