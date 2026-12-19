#!/usr/bin/env bash
# Creates the business-context aspect type in Knowledge Catalog (formerly Dataplex Universal
# Catalog) and attaches an example aspect to one BigQuery table.
# Usage: PROJECT=your-gcp-project REGION=eu ./knowledge_catalog/setup.sh
set -euo pipefail
: "${PROJECT:?set PROJECT}"
: "${REGION:?set REGION, the BigQuery location of your datasets, for example eu}"
HERE="$(cd "$(dirname "$0")" && pwd)"

gcloud services enable dataplex.googleapis.com datacatalog.googleapis.com --project="$PROJECT"

# A global aspect type can be used on entries in any region, so one definition covers every dataset.
gcloud dataplex aspect-types create business-context \
  --project="$PROJECT" --location=global \
  --display-name="Business context" \
  --description="Owner, domain, grain, refresh and certification for final tables." \
  --metadata-template-file-name="$HERE/business_context_aspect.json"

# BigQuery tables already have entries in the @bigquery entry group. Attach the example aspect to one.
ENTRY="bigquery.googleapis.com/projects/$PROJECT/datasets/sales_final/tables/bookings"
sed "s/your-gcp-project/$PROJECT/" "$HERE/example_aspect.yaml" > /tmp/business_context_aspect.yaml
gcloud dataplex entries update-aspects "$ENTRY" \
  --project="$PROJECT" --location="$REGION" --entry-group=@bigquery \
  --aspects=/tmp/business_context_aspect.yaml

echo "Aspect type created and attached to sales_final.bookings."
