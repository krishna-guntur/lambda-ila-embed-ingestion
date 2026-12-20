import boto3
from opensearchpy import OpenSearch, RequestsHttpConnection, AWSV4SignerAuth
import json
import os
from dotenv import load_dotenv
load_dotenv()

aws_session = boto3.Session()

def get_s3_client():
    s3_client = aws_session.client("s3", region_name="us-east-1")
    return s3_client

def get_bedrock_client():
    embed_model = aws_session.client("bedrock-runtime", region_name="us-east-1")
    return embed_model

# NOT IN USE
def get_opensearch_client():
    credentials = aws_session.get_credentials()
    OPENSEARCH_HOST = os.getenv("OPENSEARCH_HOST")
    REGION = (
        os.getenv("AWS_REGION_NAME")
        or os.getenv("AWS_REGION")
        or aws_session.region_name
        or "us-east-1"
    )
    OPENSEARCH_SERVICE = os.getenv("OPENSEARCH_SERVICE") or "es"

    auth = AWSV4SignerAuth(
        credentials=credentials,
        region=REGION,
        service=OPENSEARCH_SERVICE
    )

    opensearch_client = OpenSearch(
        hosts=[{"host": OPENSEARCH_HOST, 
                "port":443}],
        http_auth=auth,
        use_ssl=True,
        verify_certs=True,
        connection_class=RequestsHttpConnection
    )

    return opensearch_client

def move_to_processed(bucket: str, objectKey: str):
    s3_client = aws_session.client("s3", region_name="us-east-1")
    filename = objectKey.split("/")[-1]
    print(f"Moving {objectKey} to processed folder")
    processed_path = (
        os.getenv("PROCESSED_PREFIX")
        or os.getenv("PROCESSED_PATH")
        or "processed/"
    )
    destination_key = f"{processed_path}{filename}"

    s3_client.copy_object(
        Bucket=bucket,
        CopySource={
            "Bucket":bucket,
            "Key":objectKey
        },
        Key=destination_key
    )

    s3_client.delete_object(
        Bucket=bucket,
        Key=objectKey
    )

def insert_s3_vector(embedding: dict):
    s3_vec_client = aws_session.client("s3vectors", region_name="us-east-1")
    s3_vec_client.put_vectors(
        vectorBucketName=os.getenv("S3_VECTOR_BUCKET"),
        indexName=os.getenv("S3_EMBED_INDEX"),
        vectors=[{
            "key": embedding["chunk_id"],
            "data": {"float32": embedding["embedding"]},
            "metadata": {
                "source": embedding["source"],
                "page_number": embedding["page_number"]
            },
        }],
    )

def insert_s3_embed_metadata(metadata: dict):
    s3_client = aws_session.client("s3", region_name="us-east-1")
    metadata["source"] = metadata["source"].replace(os.getenv("INPUT_PREFIX"), "")
    json_dict = json.dumps(metadata, indent=4)
    
    s3_client.put_object(
        Bucket=os.getenv("S3_METADATA_BUCKET"),
        Key=f"{os.getenv('S3_METADATA_EMBED_KEY')}{metadata["chunk_id"]}.json",
        Body=json_dict,
        ContentType="application/json"
    )



