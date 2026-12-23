# Supreme Court Judgment Ingestion

AWS Lambda pipeline for turning Indian Supreme Court judgment PDFs into searchable vector records. The pipeline extracts page text, chunks it, creates embeddings with Amazon Bedrock, and stores both vectors and chunk text for later retrieval.

## Pipeline

```mermaid
flowchart LR
    PDF[Judgment PDF] -->|S3 object event| Queue[Amazon SQS]
    Queue --> Lambda[AWS Lambda<br/>ila_embed_ingest.handler.lambda_handler]
    Lambda --> Read[Read PDF from S3]
    Read --> Extract[pypdf<br/>extract text by page]
    Extract --> Chunk[Chunk each page<br/>500 words, 50-word overlap]
    Chunk --> Embed[Amazon Bedrock<br/>Nova 2 Multimodal Embeddings]
    Embed --> Vector[(S3 Vectors<br/>embedding + small metadata)]
    Chunk --> Metadata[(Regular S3 bucket<br/>JSON metadata + full text)]
    Lambda -->|after successful indexing| Processed[Move PDF to processed prefix]
```

### Processing steps

1. Amazon SQS delivers a message whose body contains an S3 event with the PDF bucket and object key.
2. The Lambda downloads the PDF from Amazon S3 and uses `pypdf` to extract text page by page.
3. Each page is split into chunks of up to 500 words with a 50-word overlap. Each chunk receives a UUID.
4. Amazon Bedrock generates a 1,024-dimensional embedding using `amazon.nova-2-multimodal-embeddings-v1:0` by default.
5. The vector and compact metadata (`source` and `page_number`) are written to the configured S3 Vectors bucket and index. The full chunk text and metadata are written as JSON objects in a regular S3 bucket, using the chunk UUID as the object name.
6. After all chunks for the PDF are processed, the original PDF is copied to the processed prefix and removed from its input key.

The handler re-raises processing errors so the SQS/Lambda event source can retry or route failed messages according to its configuration. The 6.2-second delay after each vector write paces embedding work; any other callers or concurrent workers still contribute to the account and Region quota.

Scanned PDFs without selectable text may produce empty chunks. OCR is not currently part of this pipeline.

## Project layout

```text
lambda-ila-embed-ingestion/
├── pyproject.toml
├── uv.lock
├── requirements-lambda.txt
└── src/
    └── ila_embed_ingest/
        ├── handler.py
        ├── ingestion/
        │   ├── chunker.py
        │   ├── emdedder.py
        │   └── loader.py
        └── utils/
            └── aws_client.py
```

The project targets Python 3.12 and uses `uv` for dependency management. The current ingestion path writes to S3 Vectors; the OpenSearch helper and dependency remain in the project but are not used by this path.

## Configuration

Set these variables in the Lambda environment. A local `.env` file can be used during development; do not commit credentials or secrets.

| Variable | Purpose |
| --- | --- |
| `AWS_REGION_NAME` | Configured AWS region. Current client helpers use `us-east-1`. |
| `EMBEDDING_MODEL` | Bedrock embedding model ID. |
| `EMBEDDING_DIMENSIONS` | Embedding dimension; must match the S3 Vectors index. |
| `S3_BUCKET` | Configured source bucket. The handler gets the bucket name from the event. |
| `INPUT_PREFIX` | Input-key prefix removed from the source name stored with chunk metadata. |
| `PROCESSED_PREFIX` | Destination prefix for processed PDFs; include a trailing `/`. |
| `S3_VECTOR_BUCKET` | S3 Vectors bucket for embeddings. |
| `S3_EMBED_INDEX` | S3 Vectors index name. |
| `S3_METADATA_BUCKET` | Regular S3 bucket for chunk JSON objects. |
| `S3_METADATA_EMBED_KEY` | Prefix for chunk JSON keys; include a trailing `/`. |

Example values (replace these with your own):

```dotenv
AWS_REGION_NAME=us-east-1
EMBEDDING_MODEL=amazon.nova-2-multimodal-embeddings-v1:0
EMBEDDING_DIMENSIONS=1024
S3_BUCKET=your-source-bucket
INPUT_PREFIX=ingestion-input/
PROCESSED_PREFIX=processed/
S3_VECTOR_BUCKET=your-vector-bucket
S3_EMBED_INDEX=your-vector-index
S3_METADATA_BUCKET=your-chunk-metadata-bucket
S3_METADATA_EMBED_KEY=metadata/
```

## Local setup

Install `uv`, then run from this directory:

```powershell
uv sync
```

The local Python version is specified in `.python-version`. Use Python 3.12 to match the deployed Lambda runtime.

## Package and deploy as a ZIP

From this directory, export and install runtime dependencies, copy the application package into the ZIP root, and create the archive:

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

Upload the archive with the AWS CLI:

```powershell
aws lambda update-function-code `
  --function-name lambda-ila-embed-ingestion `
  --zip-file fileb://lambda.zip `
  --region us-east-1
```

Set the Lambda handler to:

```text
ila_embed_ingest.handler.lambda_handler
```

## AWS permissions

The Lambda execution role needs permission to:

- Read the source PDF and copy/delete it when moving it to the processed prefix.
- Write chunk JSON objects to the metadata bucket.
- Invoke the configured Bedrock embedding model.
- Call `s3vectors:PutVectors` on the target vector index.

The Lambda event source also needs to read from the SQS queue. Scope permissions to the specific buckets, index, model, and queue used by the deployment.
