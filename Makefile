DIST    = dist
BUILD   = build
ADDON   = plugin.video.onepacepremium
REPO    = repository.onepacepremium
P2P     = service.onepace.p2p
ASSETS  = assets

V_ADDON := $(shell sed -n 's/^<addon.*version="\([^"]*\)".*/\1/p' $(ADDON)/addon.xml)
V_REPO  := $(shell sed -n 's/^<addon.*version="\([^"]*\)".*/\1/p' $(REPO)/addon.xml)
V_P2P   := $(shell sed -n 's/^<addon.*version="\([^"]*\)".*/\1/p' $(P2P)/addon.xml)

all: clean
	@echo "🚀 Building One Pace Addon Kodi Repository (Plugin v$(V_ADDON) / P2P v$(V_P2P) / Repo v$(V_REPO))..."
	@$(MAKE) build-zip ID=$(ADDON) VER=$(V_ADDON) IS_ADDON=1 WITH_SHOTS=1 --no-print-directory
	@$(MAKE) build-zip ID=$(P2P)   VER=$(V_P2P)   IS_ADDON=1 --no-print-directory
	@$(MAKE) build-zip ID=$(REPO)  VER=$(V_REPO) --no-print-directory
	@echo "🔗 Fetching third-party add-ons..."
	@python3 fetch_vendored.py
	@echo "📦 Generating repository index..."
	@python3 generate_repository.py
	@cp $(DIST)/$(REPO)/$(REPO)-$(V_REPO).zip $(DIST)/$(REPO)-$(V_REPO).zip
	@sed -e 's|REPO_URL|$(REPO)-$(V_REPO).zip|g' \
		 -e 's|V_ADDON|$(V_ADDON)|g' \
		 -e 's|V_REPO|$(V_REPO)|g' \
		 index.html.template > $(DIST)/index.html
	@rm -rf $(BUILD)
	@echo "✨ Success: $(DIST)/ is ready."

build-zip:
	@mkdir -p $(BUILD)/$(ID) $(DIST)/$(ID)
	@cp -a $(ID)/. $(BUILD)/$(ID)
	@IMG_DIR=$(if $(IS_ADDON),resources/,); \
	mkdir -p $(BUILD)/$(ID)/$${IMG_DIR} $(DIST)/$(ID)/$${IMG_DIR}; \
	cp $(ASSETS)/icon.png $(BUILD)/$(ID)/$${IMG_DIR}icon.png; \
	cp $(ASSETS)/background.png $(BUILD)/$(ID)/$${IMG_DIR}fanart.png; \
	cp $(ASSETS)/icon.png $(DIST)/$(ID)/icon.png; \
	cp $(ASSETS)/background.png $(DIST)/$(ID)/fanart.png; \
	cp $(ASSETS)/icon.png $(DIST)/$(ID)/$${IMG_DIR}icon.png; \
	cp $(ASSETS)/background.png $(DIST)/$(ID)/$${IMG_DIR}fanart.png
	@SS=$(if $(WITH_SHOTS),$(ASSETS)/screenshots,); \
	if [ -n "$$SS" ] && [ -d "$$SS" ]; then \
	mkdir -p $(BUILD)/$(ID)/resources/screenshots $(DIST)/$(ID)/resources/screenshots; \
	cp $$SS/*.jpg $(BUILD)/$(ID)/resources/screenshots/; \
	cp $$SS/*.jpg $(DIST)/$(ID)/resources/screenshots/; \
	fi
	@$(if $(IS_ADDON),find $(BUILD)/$(ID) -name "__pycache__" -exec rm -rf {} +)
	@cp $(ID)/addon.xml $(DIST)/$(ID)/
	@cd $(BUILD) && zip -r9q ../$(DIST)/$(ID)/$(ID)-$(VER).zip $(ID)
	@echo "  ✅ Built $(ID)"

test:
	@python3 tests/run.py

clean:
	@rm -rf $(BUILD) $(DIST)

.PHONY: all clean build-zip test
