SHELL := /bin/zsh

# Worker image settings (override at invocation)
CONFIG ?= publisher-config.toml
REGISTRY ?= ghcr.io
IMAGE ?= $(REGISTRY)/jrruggles/docker_test
TAG ?= latest
PLATFORM ?= linux/amd64
GHCR_OWNER ?= jrruggles
GHCR_PACKAGE ?= docker_test
WORKER_NAME ?= $(shell python3 scripts/runpod_config_vars.py --config "$(CONFIG)" --key worker_name --default runpod_worker)
TEMPLATE_NAME ?= $(shell python3 scripts/runpod_config_vars.py --config "$(CONFIG)" --key template_name --default runpod_worker)

WORKER_DIR := runpod/templates/$(TEMPLATE_NAME)

.PHONY: worker-build worker-push worker-login worker-build-push worker-info deploy-worker worker-remote-images worker-remote-delete-all

worker-build:
	docker build --platform $(PLATFORM) \
		--build-arg TEMPLATE_NAME=$(TEMPLATE_NAME) \
		--build-arg WORKER_NAME=$(WORKER_NAME) \
		-f $(WORKER_DIR)/Dockerfile \
		-t $(IMAGE):$(TAG) .

worker-push:
	docker push $(IMAGE):$(TAG)

worker-login:
	@test -n "$${GHCR_USER}" || (echo "Set GHCR_USER" && exit 1)
	@test -n "$${CR_PAT}" || (echo "Set CR_PAT" && exit 1)
	echo $$CR_PAT | docker login $(REGISTRY) -u $$GHCR_USER --password-stdin

worker-build-push: worker-build worker-push

worker-info:
	@echo "CONFIG=$(CONFIG)"
	@echo "IMAGE=$(IMAGE):$(TAG)"
	@echo "WORKER_DIR=$(WORKER_DIR)"
	@echo "TEMPLATE_NAME=$(TEMPLATE_NAME)"
	@echo "WORKER_NAME=$(WORKER_NAME)"
	@echo "PLATFORM=$(PLATFORM)"
	@echo "GHCR_OWNER=$(GHCR_OWNER)"
	@echo "GHCR_PACKAGE=$(GHCR_PACKAGE)"

# Manual deploy reminder (Runpod console)
# Steps:
# 1) Create Serverless Endpoint -> Import Docker Image
# 2) Image: $(IMAGE):$(TAG)
# 3) Min workers=0, Max workers=1, low idle timeout
# 4) Copy endpoint_id into publisher-config.toml

deploy-worker:
	@echo "Runpod deploy is manual: create serverless endpoint with image $(IMAGE):$(TAG)"

# List container versions/tags from GHCR (requires read:packages token)
worker-remote-images:
	@test -n "$${CR_PAT}" || (echo "Set CR_PAT (PAT with read:packages)" && exit 1)
	@GHCR_OWNER=$(GHCR_OWNER) GHCR_PACKAGE=$(GHCR_PACKAGE) python3 scripts/ghcr_list_versions.py

# Delete ALL container versions from GHCR (requires delete:packages token)
worker-remote-delete-all:
	@test -n "$${CR_PAT}" || (echo "Set CR_PAT (PAT with delete:packages)" && exit 1)
	@GHCR_OWNER=$(GHCR_OWNER) GHCR_PACKAGE=$(GHCR_PACKAGE) python3 scripts/ghcr_delete_all_versions.py
