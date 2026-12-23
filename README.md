# Indian Legal Assistant

AWS-hosted backend components for ingesting Indian Supreme Court judgment PDFs and preparing them for retrieval-augmented generation (RAG).

> **Current status:** the PDF ingestion Lambda is implemented. The query service is a scaffold; its Lambda handler is empty and its `main.py` only prints a greeting. A complete question-answering API is not implemented yet.

## Architecture

### Implemented: document ingestion

```mermaid
flowchart LR
    PDF[Judgment PDF] -->|S3 object event| Queue[Amazon SQS]
    Queue --> Lambda[AWS Lambda<br/>ila_embed_ingest.handler.lambda_handler]
    Lambda --> Read[Read PDF from S3]
    Read --> Extract[pypdf: extract text by page]
    Extract --> Chunk[Chunk text<br/>500 words, 50-word overlap]
    Chunk --> Embed[Amazon Bedrock<br/>Nova 2 Multimodal Embeddings]
    Embed --> Vector[(Amazon S3 Vectors<br/>vector + small metadata)]
    Chunk --> Metadata[(Regular Amazon S3 bucket<br/>chunk JSON and full text)]
    Lambda -->|after processing| Processed[Move source PDF to processed prefix]
```

For each chunk, the handler generates an embedding, writes the vector and small metadata to S3 Vectors, and writes the chunk metadata and text as a JSON object in a regular S3 bucket. The source PDF is moved to the configured processed prefix after its chunks are handled.

The handler expects an **SQS event containing an S3 event in each record body**. It extracts text with `pypdf`; scanned PDFs with no selectable text may produce empty chunks because OCR is not currently implemented.

### Planned: query service

```mermaid
flowchart LR
    Caller[Future API caller] -. not implemented .-> Query[lambda-ila-query]
    Query -. retrieve vectors .-> Vectors[(S3 Vectors)]
    Query -. load chunk JSON .-> Metadata[(Regular S3 bucket)]
    Query -. generate answer .-> Bedrock[Amazon Bedrock]
```

The query project currently contains no retrieval or answer-generation logic. The diagram shows the intended integration points, not a working request flow.

## Repository layout

```text
.
├── README.md
├── lambda-ila-embed-ingestion/
    ├── pyproject.toml
    ├── uv.lock
    └── src/ila_embed_ingest/
        ├── handler.py
        ├── ingestion/
        │   ├── chunker.py
        │   ├── emdedder.py
        │   └── loader.py
        └── utils/aws_client.py

```

Each service is a separate `uv` project with its own `pyproject.toml`, `uv.lock`, Python version file, and environment. The ingestion project targets Python 3.12 and uses boto3, pypdf, python-dotenv, and opensearch-py (the current ingestion path writes to S3 Vectors; the OpenSearch helper is marked unused).

## Ingestion configuration

Set these variables in the Lambda configuration or in a local `.env` file for development. Do not commit real credentials or secrets.

| Variable | Purpose |
| --- | --- |
| `AWS_REGION_NAME` | Configured AWS region. The current client helpers explicitly create clients in `us-east-1`. |
| `EMBEDDING_MODEL` | Bedrock model ID, for example `amazon.nova-2-multimodal-embeddings-v1:0`. |
| `EMBEDDING_DIMENSIONS` | Embedding vector dimension; must match the S3 Vectors index dimension. |
| `S3_BUCKET` | Configured source bucket name. The handler reads the bucket name from the S3 event. |
| `INPUT_PREFIX` | Prefix removed from the source name before metadata is written. |
| `PROCESSED_PREFIX` | Destination prefix for processed PDFs; use a trailing `/`, such as `processed/`. |
| `S3_VECTOR_BUCKET` | S3 Vectors bucket that stores embeddings. |
| `S3_EMBED_INDEX` | S3 Vectors index name. |
| `S3_METADATA_BUCKET` | Regular S3 bucket that stores chunk JSON objects. |
| `S3_METADATA_EMBED_KEY` | Prefix for chunk JSON object keys; use a trailing `/`, such as `metadata/`. |

Each chunk is identified by a UUID. Its JSON object key is formed from `S3_METADATA_EMBED_KEY` and that UUID. The S3 Vectors record uses the UUID as its key and stores the embedding plus the source name and page number.

## Local development

Install `uv`, then work in the individual service directory:

```powershell
cd lambda-ila-embed-ingestion
uv sync
```

The query service has its own environment:

```powershell
cd lambda-ila-query
uv sync
```

There is no root `uv` workspace; dependencies are resolved independently for each service.

## Deploying the ingestion Lambda as a ZIP

From `lambda-ila-embed-ingestion`, export and install runtime dependencies into a package directory, then add the application package and zip its contents:

```powershell
uv export --no-dev --format requirements-txt --output-file requirements-lambda.txt

if (Test-Path .\package) {
  Remove-Item -LiteralPath .\package -Recurse -Force
}
New-Item -ItemType Directory -Path .\package | Out-Null
uv pip install --target .\package --requirements .\requirements-lambda.txt
Copy-Item .\src\ila_embed_ingest .\package\ila_embed_ingest -Recurse -Force
Compress-Archive -Path .\package\* -DestinationPath .\lambda.zip -Force
```

Upload the ZIP with the AWS CLI, replacing the function name or region if needed:

```powershell
aws lambda update-function-code `
  --function-name lambda-ila-embed-ingestion `
  --zip-file fileb://lambda.zip `
  --region us-east-1 `
  --profile dev
```

The Lambda handler setting must be:

```text
ila_embed_ingest.handler.lambda_handler
```

The Lambda execution role needs permissions for the configured S3 source and metadata buckets, Bedrock model invocation, and `s3vectors:PutVectors` on the target vector index. The event source must deliver SQS messages whose bodies contain S3 event records.

## Operational notes

- The ingestion handler waits **6.2 seconds after each vector write** to pace embedding requests. This delay is per running Lambda execution; other workers or callers can still add traffic against the account and Region quota.
- Chunk IDs are generated as UUIDs, so reprocessing a PDF creates new vector keys rather than updating prior chunk vectors.
- The source PDF is moved only after all chunks in the SQS record have been processed successfully. Processing failures are re-raised for the event source to handle.
- The query service, citation rendering, OCR, automated infrastructure deployment, and a complete end-to-end RAG flow remain to be implemented.
