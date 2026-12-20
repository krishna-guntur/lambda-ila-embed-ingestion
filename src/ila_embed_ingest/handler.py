import json
import logging
from urllib.parse import unquote_plus
import time

from ila_embed_ingest.utils.aws_client import get_s3_client, move_to_processed, insert_s3_vector, insert_s3_embed_metadata

from ila_embed_ingest.ingestion.chunker import chunker
from ila_embed_ingest.ingestion.emdedder import embedder
from ila_embed_ingest.ingestion.loader import load_pdf


logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

s3_client = get_s3_client()

def lambda_handler(event, context):

    try:
        logger.info(
            "Starting ingestion for %d SQS record(s)",
            len(event.get("Records", [])),
        )
        for sqs_record in event["Records"]:
            s3_event = json.loads(sqs_record["body"])
            for s3_record in s3_event["Records"]:
                bucket = s3_record["s3"]["bucket"]["name"]
                object_key = unquote_plus(s3_record["s3"]["object"]["key"])

            response = s3_client.get_object(
                Bucket=bucket,
                Key=object_key
            )

            pdf_content = response["Body"].read()
            logger.info("Loaded PDF from s3://%s/%s", bucket, object_key)
            pages = load_pdf(pdf_content, source=object_key)
            chunks = chunker(pages)
            logger.info(
                "Extracted %d page(s) and created %d chunk(s)",
                len(pages),
                len(chunks),
            )

            indexed_chunks = 0
            for chunk in chunks:
                emdebbing = embedder(chunk.get("content"))        
                embed_dict = {
                    "chunk_id": chunk["chunk_id"],
                    "source": chunk["source"],
                    "page_number": chunk["page_number"],
                    "embedding": emdebbing
                }

                meta_dict = {
                    "chunk_id": chunk["chunk_id"],
                    "source": chunk["source"],
                    "page_number": chunk["page_number"],
                    "content": chunk["content"]
                }

                insert_s3_embed_metadata(meta_dict)

                insert_s3_vector(embed_dict)
                indexed_chunks += 1
                time.sleep(6.2)

            
            logger.info(
                "Indexed %d chunk(s) from s3://%s/%s",
                indexed_chunks,
                bucket,
                object_key,
            )

            logger.info(
                "Moving the processed file s3://%s/%s", 
                bucket, 
                object_key
            )

            move_to_processed(bucket, object_key)

            logger.info(
                "Ingestion process completed for s3://%s/%s", 
                bucket, 
                object_key
            )

    except Exception:
        raise

    return {"statusCode": 200}
