# Caso 19: Contract Redlining
# Uso: make <objetivo> ENV=dev   (ejecutar desde cases/19-contract-redlining)

CASE      := contract-redlining
ENV       ?= dev
ROOT      := ../..
TAG       ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo local)

.PHONY: install test eval eval-live samples manifest package-gcp build-aws push-aws build-azure push-azure \
        build-gateway-aws push-gateway-aws build-gateway-gcp build-gateway-azure upload-aws upload-gcp upload-azure \
        tf-aws tf-gcp tf-azure cdk-synth bicep-build run-local-aws run-local-azure

install:            ## Instala dependencias de desarrollo
	pip install -e $(ROOT)/platform/agentkit[dev] -e .

test:               ## Pruebas unitarias (sin credenciales)
	pytest -q

eval:               ## Golden set en modo replay (CI)
	python evals/run_eval.py --mode replay

eval-live:          ## Golden set contra el modelo real de AGENT_CLOUD
	python evals/run_eval.py --mode live --golden $${GOLDEN:-evals/golden_set.sample.jsonl}

samples:            ## Regenera los contratos de ejemplo (.docx y metadatos) en sample_data/contracts/inbox
	python scripts/make_samples.py

manifest:           ## Manifiesto del complemento de Word (requiere GATEWAY_URL y CLIENT_ID)
	python scripts/make_manifest.py --gateway-url $${GATEWAY_URL} --client-id $${CLIENT_ID}

# ---------- AWS ----------
build-aws:          ## Imagen ARM64 para AgentCore Runtime
	docker buildx build --platform linux/arm64 -f Dockerfile.aws -t $(CASE):$(TAG) $(ROOT)

push-aws:           ## Publica en ECR (requiere ECR_URL de la salida de Terraform)
	aws ecr get-login-password | docker login --username AWS --password-stdin $${ECR_URL%%/*}
	docker tag $(CASE):$(TAG) $${ECR_URL}:$(TAG) && docker push $${ECR_URL}:$(TAG)

build-gateway-aws:  ## Imagen del gateway para Lambda (ARM64)
	docker buildx build --platform linux/arm64 --provenance=false -f Dockerfile.gateway-lambda -t $(CASE)-gateway:$(TAG) $(ROOT)

push-gateway-aws:   ## Publica en el mismo repositorio de ECR con etiqueta gateway-<tag>
	aws ecr get-login-password | docker login --username AWS --password-stdin $${ECR_URL%%/*}
	docker tag $(CASE)-gateway:$(TAG) $${ECR_URL}:gateway-$(TAG) && docker push $${ECR_URL}:gateway-$(TAG)

upload-aws:         ## Sube los playbooks (y con SAMPLES=1 los contratos de ejemplo) al bucket (requiere BUCKET)
	aws s3 cp sample_data/contracts/playbooks s3://$${BUCKET}/contracts/playbooks --recursive
	[ -z "$${SAMPLES}" ] || aws s3 cp sample_data/contracts/inbox s3://$${BUCKET}/contracts/inbox --recursive

run-local-aws:      ## Ejecuta el runtime localmente en :8080
	PYTHONPATH=src python -m redline_agent.runtimes.aws_agentcore

tf-aws:             ## Terraform AWS
	cd infra/terraform/aws && terraform init && terraform apply -var env=$(ENV) -var image_tag=$(TAG)

cdk-synth:          ## Sintetiza la alternativa CDK
	cd infra/cdk && cdk synth -c env=$(ENV)

# ---------- Google Cloud ----------
package-gcp:        ## Empaqueta el código fuente para Agent Engine
	rm -rf dist/gcp-source && mkdir -p dist/gcp-source
	cp -r src/redline_agent dist/gcp-source/ && cp -r prompts dist/gcp-source/redline_agent/prompts
	cp -r $(ROOT)/platform/agentkit/src/agentkit dist/gcp-source/
	cp requirements-gcp.txt dist/gcp-source/requirements.txt
	tar -czf dist/gcp-source.tar.gz -C dist/gcp-source .

build-gateway-gcp:  ## Imagen del gateway para Cloud Run (requiere AR_REPO de la salida artifact_registry)
	docker build --platform linux/amd64 --build-arg CLOUD=gcp -f Dockerfile.gateway -t $${AR_REPO}/gateway:$(TAG) $(ROOT)
	docker push $${AR_REPO}/gateway:$(TAG)

upload-gcp:         ## Sube los playbooks (y con SAMPLES=1 los contratos de ejemplo) al bucket (requiere BUCKET)
	gcloud storage cp -r sample_data/contracts/playbooks gs://$${BUCKET}/contracts/
	[ -z "$${SAMPLES}" ] || gcloud storage cp -r sample_data/contracts/inbox gs://$${BUCKET}/contracts/

tf-gcp: package-gcp ## Terraform Google Cloud (incluye el Reasoning Engine)
	cd infra/terraform/gcp && terraform init && terraform apply -var env=$(ENV)

# ---------- Azure ----------
build-azure:        ## Imagen para hosted agent de Foundry
	docker build --platform linux/amd64 -f Dockerfile.azure -t $(CASE):$(TAG) $(ROOT)

push-azure:         ## Publica en ACR (requiere ACR_NAME)
	az acr login --name $${ACR_NAME}
	docker tag $(CASE):$(TAG) $${ACR_NAME}.azurecr.io/$(CASE):$(TAG) && docker push $${ACR_NAME}.azurecr.io/$(CASE):$(TAG)

build-gateway-azure: ## Imagen del gateway para Container Apps (requiere ACR_NAME)
	az acr login -n $${ACR_NAME}
	docker build --platform linux/amd64 --build-arg CLOUD=azure -f Dockerfile.gateway -t $${ACR_NAME}.azurecr.io/$(CASE)-gateway:$(TAG) $(ROOT)
	docker push $${ACR_NAME}.azurecr.io/$(CASE)-gateway:$(TAG)

upload-azure:       ## Sube los playbooks (y con SAMPLES=1 los contratos de ejemplo) (requiere STORAGE_ACCOUNT y CONTAINER)
	az storage blob upload-batch --auth-mode login --account-name $${STORAGE_ACCOUNT} -d $${CONTAINER} --destination-path contracts/playbooks -s sample_data/contracts/playbooks --overwrite
	[ -z "$${SAMPLES}" ] || az storage blob upload-batch --auth-mode login --account-name $${STORAGE_ACCOUNT} -d $${CONTAINER} --destination-path contracts/inbox -s sample_data/contracts/inbox --overwrite

run-gateway-local:  ## Gateway local en :8080 (requiere ENTRA_TENANT_ID y ENTRA_AUDIENCE; ver README, fase 3)
	PYTHONPATH=src gunicorn -w 1 --threads 4 -t 300 -b 127.0.0.1:8080 "redline_agent.serve:create_flask_app()"

run-local-azure:    ## Ejecuta el hosted agent localmente en :8088
	PYTHONPATH=src python -m redline_agent.runtimes.azure_foundry

tf-azure:           ## Terraform Azure
	cd infra/terraform/azure && terraform init && terraform apply -var env=$(ENV)

bicep-build:        ## Valida la alternativa Bicep
	az bicep build --file infra/bicep/main.bicep
