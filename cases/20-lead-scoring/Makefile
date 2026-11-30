# Caso 20: Lead Scoring Agent
# Uso: make <objetivo> ENV=dev   (ejecutar desde cases/20-lead-scoring)

CASE      := lead-scoring
ENV       ?= dev
ROOT      := ../..
TAG       ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo local)

.PHONY: install test eval eval-live samples package-scheduler-aws upload-aws upload-gcp upload-azure package-gcp build-aws push-aws build-azure push-azure \
        tf-aws tf-gcp tf-azure cdk-synth bicep-build run-local-aws run-local-azure

install:            ## Instala dependencias de desarrollo
	pip install -e $(ROOT)/platform/agentkit[dev] -e .

test:               ## Pruebas unitarias (sin credenciales)
	pytest -q

eval:               ## Golden set en modo replay (CI)
	python evals/run_eval.py --mode replay

eval-live:          ## Golden set contra el modelo real de AGENT_CLOUD
	python evals/run_eval.py --mode live --golden $${GOLDEN:-evals/golden_set.sample.jsonl}

samples:            ## Regenera los datos sintéticos (historial de 24 meses, leads nuevos, firmografía)
	python scripts/make_samples.py

# ---------- AWS ----------
build-aws:          ## Imagen ARM64 para AgentCore Runtime
	docker buildx build --platform linux/arm64 -f Dockerfile.aws -t $(CASE):$(TAG) $(ROOT)

push-aws:           ## Publica en ECR (requiere ECR_URL de la salida de Terraform)
	aws ecr get-login-password | docker login --username AWS --password-stdin $${ECR_URL%%/*}
	docker tag $(CASE):$(TAG) $${ECR_URL}:$(TAG) && docker push $${ECR_URL}:$(TAG)

package-scheduler-aws: ## Empaqueta la Lambda genérica de las tareas programadas
	rm -rf build/scheduler && mkdir -p build/scheduler
	pip install "boto3>=1.40" -t build/scheduler -q
	cp $(ROOT)/platform/scheduler/aws_lambda_invoke.py build/scheduler/

upload-aws:         ## Sube configuración, historial y ejemplos al bucket (requiere BUCKET)
	aws s3 cp sample_data/leads s3://$${BUCKET}/leads --recursive

run-local-aws:      ## Ejecuta el runtime localmente en :8080
	PYTHONPATH=src python -m lead_agent.runtimes.aws_agentcore

tf-aws:             ## Terraform AWS
	cd infra/terraform/aws && terraform init && terraform apply -var env=$(ENV) -var image_tag=$(TAG)

cdk-synth:          ## Sintetiza la alternativa CDK
	cd infra/cdk && cdk synth -c env=$(ENV)

# ---------- Google Cloud ----------
package-gcp:        ## Empaqueta el código fuente para Agent Engine
	rm -rf dist/gcp-source && mkdir -p dist/gcp-source
	cp -r src/lead_agent dist/gcp-source/ && cp -r prompts dist/gcp-source/lead_agent/prompts
	cp -r $(ROOT)/platform/agentkit/src/agentkit dist/gcp-source/
	cp requirements-gcp.txt dist/gcp-source/requirements.txt
	tar -czf dist/gcp-source.tar.gz -C dist/gcp-source .

upload-gcp:         ## Sube configuración, historial y ejemplos al bucket (requiere BUCKET)
	gcloud storage cp -r sample_data/leads gs://$${BUCKET}/

tf-gcp: package-gcp ## Terraform Google Cloud (incluye el Reasoning Engine)
	cd infra/terraform/gcp && terraform init && terraform apply -var env=$(ENV)

# ---------- Azure ----------
build-azure:        ## Imagen para hosted agent de Foundry
	docker build --platform linux/amd64 -f Dockerfile.azure -t $(CASE):$(TAG) $(ROOT)

push-azure:         ## Publica en ACR (requiere ACR_NAME)
	az acr login --name $${ACR_NAME}
	docker tag $(CASE):$(TAG) $${ACR_NAME}.azurecr.io/$(CASE):$(TAG) && docker push $${ACR_NAME}.azurecr.io/$(CASE):$(TAG)

upload-azure:       ## Sube configuración, historial y ejemplos (requiere STORAGE_ACCOUNT y CONTAINER)
	az storage blob upload-batch --auth-mode login --account-name $${STORAGE_ACCOUNT} -d $${CONTAINER} --destination-path leads -s sample_data/leads --overwrite

run-local-azure:    ## Ejecuta el hosted agent localmente en :8088
	PYTHONPATH=src python -m lead_agent.runtimes.azure_foundry

tf-azure:           ## Terraform Azure
	cd infra/terraform/azure && terraform init && terraform apply -var env=$(ENV)

bicep-build:        ## Valida la alternativa Bicep
	az bicep build --file infra/bicep/main.bicep
