.PHONY: godot-import godot-test godot-export-map godot-export-narrative-map godot-map-check godot-map-check-narrative godot-export-web godot-check assets-validate assets-plan assets-mmx-dry-run assets-mmx-generate assets-svg-generate assets-svg-check assets-process-sprite assets-blender-install assets-blender-character assets-blender-characters assets-blender-character-preview assets-blender-cafe assets-blender-campus assets-blender-town assets-blender-town-previews assets-blender-all
.PHONY: assets-world
assets-world: ## 生成小镇基础模型
	pnpm --dir $(FRONTEND_DIR) assets:world

GODOT ?= godot
GODOT_PROJECT_DIR := godot/world-client
GODOT_WEB_OUTPUT := $(CURDIR)/$(FRONTEND_DIR)/public/godot-world/index.html
GODOT_MAP_SCENE ?= res://scenes/maps/campus_world.tscn
GODOT_MAP_ID ?= campus-world-v2
GODOT_MAP_OUTPUT ?= $(CURDIR)/scenarios/campus_world/map/world-map.json
GODOT_NARRATIVE_MAP_SCENE := res://scenes/maps/narrative_world.tscn
GODOT_NARRATIVE_MAP_ID := narrative-world-v1
GODOT_NARRATIVE_MAP_OUTPUT := $(CURDIR)/scenarios/narrative_world/map/world-map.json
ASSET_PIPELINE := $(BACKEND_RUN) python -X utf8 ../scripts/assets/pipeline.py
BLENDER ?= .tools/blender/blender
MMX_JOB ?=
SPRITE_SOURCE ?=
SPRITE_OUTPUT ?=
godot-import: ## 导入 Godot 工程
	$(GODOT) --headless --editor --path $(GODOT_PROJECT_DIR) --quit

godot-test: godot-import ## 执行 Godot 测试
	$(GODOT) --headless --path $(GODOT_PROJECT_DIR) --script res://tests/run_tests.gd

godot-export-map: godot-import ## 导出校园地图
	$(GODOT) --headless --path $(GODOT_PROJECT_DIR) \
		--script res://scripts/editor/export_world_map.gd -- \
		--source $(GODOT_MAP_SCENE) \
		--output "$(GODOT_MAP_OUTPUT)" \
		--map-id $(GODOT_MAP_ID)

godot-export-narrative-map: godot-import ## 导出小镇地图
	$(GODOT) --headless --path $(GODOT_PROJECT_DIR) \
		--script res://scripts/editor/export_world_map.gd -- \
		--source $(GODOT_NARRATIVE_MAP_SCENE) \
		--output "$(GODOT_NARRATIVE_MAP_OUTPUT)" \
		--map-id $(GODOT_NARRATIVE_MAP_ID)

godot-map-check godot-map-check-narrative: godot-import ## 核对地图导出结果
	$(BOOT) map "$(GODOT)" "$(GODOT_PROJECT_DIR)" "$(if $(filter godot-map-check,$@),$(GODOT_MAP_SCENE),$(GODOT_NARRATIVE_MAP_SCENE))" "$(if $(filter godot-map-check,$@),$(GODOT_MAP_ID),$(GODOT_NARRATIVE_MAP_ID))" "$(if $(filter godot-map-check,$@),$(GODOT_MAP_OUTPUT),$(GODOT_NARRATIVE_MAP_OUTPUT))"

godot-export-web: godot-import ## 构建 Godot Web 客户端
	$(BOOT) mkdir "$(dir $(GODOT_WEB_OUTPUT))"
	$(GODOT) --headless --path $(GODOT_PROJECT_DIR) --export-release Web "$(GODOT_WEB_OUTPUT)"
	node scripts/patch-godot-web-lan-http.mjs "$(GODOT_WEB_OUTPUT)"

godot-check: godot-test godot-map-check godot-map-check-narrative godot-export-web ## 检查 Godot 全管线

assets-validate: ## 校验资产清单
	$(ASSET_PIPELINE) validate

assets-plan: ## 预览资产计划
	$(ASSET_PIPELINE) plan

assets-mmx-dry-run: ## 预览指定 MMX_JOB
	$(if $(MMX_JOB),,$(error MMX_JOB is required))
	$(ASSET_PIPELINE) generate --job "$(MMX_JOB)" --dry-run

assets-mmx-generate: ## 生成指定 MMX_JOB，可能计费
	$(if $(MMX_JOB),,$(error MMX_JOB is required))
	$(ASSET_PIPELINE) generate --job "$(MMX_JOB)"

SVG_SCENARIO ?=
SVG_CHARACTER ?=
SVG_FILTERS = $(if $(SVG_SCENARIO),--scenario $(SVG_SCENARIO)) $(if $(SVG_CHARACTER),--character $(SVG_CHARACTER))

assets-svg-generate: ## 生成角色 SVG
	$(BACKEND_RUN) python -X utf8 ../scripts/assets/generate_svg_characters.py $(SVG_FILTERS)

assets-svg-check: ## 核对角色 SVG
	$(BACKEND_RUN) python -X utf8 ../scripts/assets/generate_svg_characters.py $(SVG_FILTERS) --check

assets-process-sprite: ## 转换 SPRITE_SOURCE 到 SPRITE_OUTPUT
	$(if $(SPRITE_SOURCE),,$(error SPRITE_SOURCE is required))
	$(if $(SPRITE_OUTPUT),,$(error SPRITE_OUTPUT is required))
	$(BACKEND_RUN) python -X utf8 ../scripts/assets/process_sprite.py \
		"../$(SPRITE_SOURCE)" "../$(SPRITE_OUTPUT)"

assets-blender-install: ## 安装资产工具所需 Blender
	$(BACKEND_RUN) python -X utf8 ../scripts/assets/install_blender.py

CHARACTER_SCENARIO ?= narrative_world
CHARACTER_ID ?= truman
CHARACTER_ANIMATION ?= walk
CHARACTER_FRAME ?= 7

assets-blender-character: ## 构建指定角色
	$(BACKEND_RUN) python -X utf8 ../scripts/assets/build_3d_character.py \
		--scenario $(CHARACTER_SCENARIO) --character $(CHARACTER_ID) \
		--blender "$(abspath $(BLENDER))"

assets-blender-characters: ## 构建全部启用角色
	$(BACKEND_RUN) python -X utf8 ../scripts/assets/build_3d_character.py \
		--scenario $(CHARACTER_SCENARIO) --all-enabled \
		--blender "$(abspath $(BLENDER))"

assets-blender-character-preview: assets-blender-character ## 渲染角色预览
	"$(BLENDER)" --background art/blender/characters/$(CHARACTER_SCENARIO)/$(CHARACTER_ID).blend \
		--python-exit-code 1 --python scripts/assets/blender/render_character_preview.py -- \
		--output art/generated/previews/$(CHARACTER_SCENARIO)/$(CHARACTER_ID).png \
		--animation $(CHARACTER_ANIMATION) --frame $(CHARACTER_FRAME)

assets-blender-cafe: ## 构建咖啡馆
	"$(BLENDER)" --background --factory-startup --python-exit-code 1 \
		--python scripts/assets/blender/build_cafe_kit.py -- \
		--output godot/world-client/assets/scenarios/campus_world/locations/studio_cafe/studio_cafe.glb \
		--source art/blender/scenarios/campus_world/studio_cafe.blend

assets-blender-campus: ## 构建校园地标
	"$(BLENDER)" --background --factory-startup --python-exit-code 1 \
		--python scripts/assets/blender/build_campus_landmarks.py -- \
		--output godot/world-client/assets/scenarios/campus_world/environment/campus_landmarks.glb \
		--source art/blender/scenarios/campus_world/campus_landmarks.blend

assets-blender-town: ## 构建小镇
	"$(BLENDER)" --background --factory-startup --python-exit-code 1 \
		--python scripts/assets/blender/build_narrative_town.py -- \
		--output godot/world-client/assets/scenarios/narrative_world/environment/seaside_town.glb \
		--source art/blender/scenarios/narrative_world/seaside_town.blend

assets-blender-town-previews: assets-blender-town ## 渲染小镇预览
	"$(BLENDER)" --background art/blender/scenarios/narrative_world/seaside_town.blend \
		--python-exit-code 1 --python scripts/assets/blender/render_narrative_town_previews.py -- \
		--output-dir art/generated/previews/narrative_world

assets-blender-all: assets-blender-characters assets-blender-cafe assets-blender-campus assets-blender-town ## 构建全部 Blender 资产
