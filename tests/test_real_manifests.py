from seshatlib import manifest
from seshatlib.manifest import Facts

from tests.conftest import REPO

DARWIN = Facts(os="darwin", arch="arm64", user="galvarez", hostname="mac")
LINUX = Facts(os="linux", arch="amd64", user="gonzalo", hostname="pi")


def test_real_bundles_load_and_validate():
    bundles = manifest.load_bundles(REPO)
    assert set(bundles) == {"default", "llm.client", "localllm.server"}
    assert bundles["default"].automatic is True
    assert bundles["llm.client"].automatic is False
    assert bundles["llm.client"].depends_on == ["default"]
    assert bundles["localllm.server"].automatic is False
    assert bundles["localllm.server"].depends_on == ["default"]


def test_real_bundles_no_overlaps():
    bundles = manifest.load_bundles(REPO)
    manifest.check_overlaps(bundles, DARWIN)
    manifest.check_overlaps(bundles, LINUX)


def test_real_default_digest_computes_on_both_platforms():
    bundles = manifest.load_bundles(REPO)
    d_mac = manifest.bundle_source_digest(bundles["default"], REPO, DARWIN)
    d_linux = manifest.bundle_source_digest(bundles["default"], REPO, LINUX)
    assert d_mac != d_linux
    assert d_mac == manifest.bundle_source_digest(bundles["default"], REPO, DARWIN)


def test_real_default_target_coverage():
    bundles = manifest.load_bundles(REPO)
    darwin_targets = {t.id: t for t in manifest.resolve_targets(bundles["default"], DARWIN)}
    linux_targets = {t.id: t for t in manifest.resolve_targets(bundles["default"], LINUX)}

    for tid in (
        "shell.bashrc",
        "shell.bash_profile",
        "screen.screenrc",
        "tmux.conf",
        "shell.zshenv",
        "ideavim.rc",
        "aider.conf",
        "claude.statusline",
        "claude.settings.statusline",
        "vim.tree",
        "nvim.tree",
        "tmux.resurrect",
        "tmux.continuum",
        "seshat.bin",
        "herdr.config",
        "herdr.move_pane",
    ):
        assert tid in darwin_targets, tid
        assert tid in linux_targets, tid

    for tid in (
        "vscode.settings",
        "vscode.keybindings",
        "vscode.insiders.settings",
        "vscode.insiders.keybindings",
        "iterm.blackbeast",
    ):
        assert tid in darwin_targets, tid
        assert tid not in linux_targets, tid

    assert darwin_targets["aider.conf"].source == "aider/aider.openai.conf.yml"
    assert linux_targets["aider.conf"].source == "aider/aider.conf.yml"
    assert darwin_targets["claude.statusline"].mode == 0o755
    assert darwin_targets["herdr.move_pane"].mode == 0o755
    assert darwin_targets["herdr.config"].validate == ["toml"]

    dests = [t.destination for t in darwin_targets.values()]
    assert "~/.config/nvim/init.lua" not in dests
    assert not any("obsidian" in (t.source or "") for t in darwin_targets.values())
    assert not any("conky" in (t.source or "") for t in darwin_targets.values())



def test_real_localllm_server_bundle_shape():
    bundles = manifest.load_bundles(REPO)
    b = bundles["localllm.server"]
    assert b.requires_commands == ["localllm"]
    assert b.requires_kauket == []
    assert b.variables["model_file"].default == "Qwen3.8-27B-UD-Q6_K.gguf"
    assert b.variables["bind"].default == "127.0.0.1"
    assert b.variables["kv_quant"].default == "q8_0"
    assert b.variables["spec_type"].default == "none"
    assert b.variables["port"].default == "8080"
    # router mode is opt-in; defaults keep every existing machine in single mode
    assert b.variables["ngl"].default == "all"
    assert b.variables["model2_alias"].default == ""
    assert b.variables["model2_file"].default == ""
    assert b.variables["models_max"].default == "1"
    assert b.variables["sleep_idle"].default == "-1"

    darwin_targets = {t.id: t for t in manifest.resolve_targets(b, DARWIN)}
    assert set(darwin_targets) == {"localllm.config"}
    assert darwin_targets["localllm.config"].template is True

    # linux since gear com/localllm 1.3.0 (setup-debian/setup-linux); the
    # systemd --user unit is linux-only
    linux_targets = {t.id: t for t in manifest.resolve_targets(b, LINUX)}
    assert set(linux_targets) == {"localllm.config", "localllm.service"}
    assert linux_targets["localllm.config"].template is True
    assert linux_targets["localllm.service"].template is False



def _render_real(bundle_name, rel_source, overrides, facts, home):
    """Render a real bundle template with its declared defaults plus overrides."""
    from seshatlib import templates

    b = manifest.load_bundles(REPO)[bundle_name]
    values = {name: var.default for name, var in b.variables.items()}
    values.update(overrides)
    ctx = templates.build_context(values, facts, b, home, "test")
    return templates.render((REPO / rel_source).read_bytes(), ctx)



def test_real_localllm_config_template_router_keys(tmp_path):
    src = "bundles/localllm.server/files/localllm-config.j2"
    single = _render_real("localllm.server", src, {}, DARWIN, tmp_path).decode()
    assert "NGL=all\n" in single
    assert "MODEL2_ALIAS=\n" in single
    assert "MODEL_ARGS=''\n" in single

    router = _render_real(
        "localllm.server", src,
        {"model2_alias": "qwen3.8-27b-think", "ngl": "0",
         "model_args": 'chat-template-kwargs={"enable_thinking":false} temp=0.7'},
        LINUX, tmp_path,
    ).decode()
    assert "NGL=0\n" in router
    assert "MODEL2_ALIAS=qwen3.8-27b-think\n" in router
    # JSON values keep their double quotes: the line is single-quoted for bash
    assert "MODEL_ARGS='chat-template-kwargs={\"enable_thinking\":false} temp=0.7'\n" in router


def test_real_llm_client_bundle_shape():
    bundles = manifest.load_bundles(REPO)
    b = bundles["llm.client"]
    # client-only, secret-free: the router has no API key by design
    assert b.requires_commands == ["claude", "qwen"]
    assert b.requires_kauket == []
    assert b.variables["router_url"].default == "https://llmrouter.lab.gn.al"
    assert b.variables["default_model"].default == "auto"
    # OpenCode follows default_model unless a machine sets its own
    assert b.variables["opencode_model"].default == ""
    # direct llama-server entries are opt-in (offline use)
    assert b.variables["local_host"].default == ""
    assert b.variables["local_alias"].default == "qwen3.8-27b-code"
    assert b.variables["local_alias2"].default == "qwen3.8-27b-think"

    for facts in (DARWIN, LINUX):
        targets = {t.id: t for t in manifest.resolve_targets(b, facts)}
        assert set(targets) == {"claude.settings.router", "qwen.settings.router", "qwen.env", "opencode.config"}
        assert targets["opencode.config"].owns == [
            "/autoupdate", "/share", "/model", "/small_model", "/provider",
        ]
        assert targets["opencode.config"].template is True
        assert targets["claude.settings.router"].owns == ["/env", "/modelPicker"]
        assert targets["claude.settings.router"].template is True
        assert targets["qwen.settings.router"].owns == [
            "/modelProviders", "/primaryModel", "/model", "/security",
        ]
        assert targets["qwen.settings.router"].template is True
        assert targets["qwen.env"].mode == 0o600


def test_real_llm_client_claude_template(tmp_path):
    import json

    src = "bundles/llm.client/files/claude-settings.json.j2"
    doc = json.loads(_render_real("llm.client", src, {}, LINUX, tmp_path))
    # rendered keys must equal `owns` exactly (installer rule)
    assert set(doc) == {"env", "modelPicker"}
    env = doc["env"]
    assert env["ANTHROPIC_BASE_URL"] == "https://llmrouter.lab.gn.al"
    assert env["ANTHROPIC_AUTH_TOKEN"] == "open"
    assert env["ANTHROPIC_API_KEY"] == ""          # blank keeps Claude Code on the gateway
    assert env["ANTHROPIC_MODEL"] == "auto"
    assert env["CLAUDE_CODE_GATEWAY_HINT_HEADERS"] == "1"
    picker = doc["modelPicker"]
    assert picker["replaceBuiltInOptions"] is True
    ids = [o["model"] for o in picker["options"]]
    assert ids[0] == "auto"
    for m in ("deepseek-flash", "claude-opus", "claude-sonnet", "qwen-local",
              "qwen4-klaus", "qwen4-minerva", "qwen-travelblock", "gpt-5.5",
              "nova-2-lite", "nova-pro"):
        assert m in ids, m
    assert all(o["label"] and o["description"] for o in picker["options"])
    by_model = {o["model"]: o for o in picker["options"]}
    # Claude rows inherit a known model's capabilities; gateway-only rows must not
    # the picker calls out each Mac's context window ("cw")
    assert by_model["qwen4-minerva"]["label"].endswith("(500k cw)")
    assert by_model["qwen4-minerva-think"]["label"].endswith("(500k cw)")
    assert by_model["qwen4-klaus"]["label"].endswith("(256k cw)")
    assert by_model["qwen4-klaus-think"]["label"].endswith("(256k cw)")
    assert by_model["qwen-minerva"]["label"] == "Qwen3.8-27B on minerva (256k cw)"
    assert by_model["qwen-minerva-think"]["label"].endswith("(256k cw)")
    # Mistral 5 Nano on minerva since 2026-12-23: 131072 window ("128k cw")
    assert by_model["mistral5-minerva"]["label"] == "Mistral 5 Nano on minerva (128k cw)"
    assert by_model["mistral5-minerva-think"]["label"].endswith("(128k cw)")
    assert "500k" not in by_model["qwen4-klaus"]["description"]
    assert by_model["claude-opus"]["behavesAs"] == "claude-opus-4-8"
    assert by_model["claude-sonnet"]["behavesAs"] == "claude-sonnet-4-6"
    assert "behavesAs" not in by_model["deepseek-flash"]
    assert "behavesAs" not in by_model["nova-2-lite"]
    assert env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"] == "200000"

    other = json.loads(_render_real(
        "llm.client", src,
        {"router_url": "http://10.1.1.140:4000", "default_model": "deepseek-flash"},
        DARWIN, tmp_path,
    ))
    assert other["env"]["ANTHROPIC_BASE_URL"] == "http://10.1.1.140:4000"
    assert other["env"]["ANTHROPIC_MODEL"] == "deepseek-flash"


def test_real_llm_client_qwen_template(tmp_path):
    import json

    src = "bundles/llm.client/files/qwen-settings.json.j2"
    doc = json.loads(_render_real("llm.client", src, {}, LINUX, tmp_path))
    assert set(doc) == {"modelProviders", "primaryModel", "model", "security"}
    entries = doc["modelProviders"]["openai"]
    ids = [m["id"] for m in entries]
    assert ids[:3] == ["auto", "auto-claude", "deepseek-flash"]
    for m in ("qwen-local", "qwen-think", "qwen4-klaus", "qwen4-minerva", "qwen-travelblock",
              "qwen-travelblock-think", "claude-opus", "claude-haiku", "gpt-5.5",
              "nova-2-lite", "nova-micro"):
        assert m in ids, m
    assert {m["baseUrl"] for m in entries} == {"https://llmrouter.lab.gn.al/v1"}
    assert {m["envKey"] for m in entries} == {"LLM_ROUTER_API_KEY"}
    by_id = {m["id"]: m for m in entries}
    assert by_id["deepseek-flash"]["generationConfig"]["contextWindowSize"] == 1000000
    # klaus serves Qwen4 at 262144 (256k cw) since 2026-12-09, minerva at 500000 (500k cw)
    assert by_id["qwen4-klaus"]["generationConfig"]["contextWindowSize"] == 262144
    assert by_id["qwen4-klaus-think"]["generationConfig"]["contextWindowSize"] == 262144
    assert by_id["qwen4-minerva"]["generationConfig"]["contextWindowSize"] == 500000
    assert by_id["qwen4-minerva"]["generationConfig"]["samplingParams"]["max_tokens"] == 32768
    assert by_id["qwen4-minerva-think"]["generationConfig"]["samplingParams"]["max_tokens"] == 32768
    assert by_id["qwen4-klaus"]["generationConfig"]["samplingParams"]["max_tokens"] == 8192
    assert by_id["qwen-travelblock"]["generationConfig"]["contextWindowSize"] == 32768
    # Qwen3.8-27B is back on minerva (2026-12-11) at its native 262144 window; klaus has no Qwen3.8 row
    assert "qwen-klaus" not in by_id
    assert by_id["qwen-minerva"]["generationConfig"]["contextWindowSize"] == 262144
    assert by_id["qwen-minerva-think"]["generationConfig"]["contextWindowSize"] == 262144
    # Mistral 5 Nano on minerva: 131072 window, 32768 output (it drafts long answers in its reasoning)
    for row in ("mistral5-minerva", "mistral5-minerva-think"):
        assert by_id[row]["generationConfig"]["contextWindowSize"] == 131072
        assert by_id[row]["generationConfig"]["samplingParams"]["max_tokens"] == 32768
    assert by_id["nova-2-lite"]["generationConfig"]["contextWindowSize"] == 1000000
    assert doc["primaryModel"] == "auto"
    assert doc["model"] == {"name": "auto", "baseUrl": "https://llmrouter.lab.gn.al/v1"}
    assert doc["security"]["auth"]["selectedType"] == "openai"

    # local_host adds DIRECT entries (code + think) after the router rows
    direct = json.loads(_render_real(
        "llm.client", src,
        {"local_host": "127.0.0.1", "default_model": "qwen3.8-27b-code"},
        DARWIN, tmp_path,
    ))
    d_entries = [m for m in direct["modelProviders"]["openai"] if m["envKey"] == "LOCAL_LLAMA_API_KEY"]
    assert [m["id"] for m in d_entries] == ["qwen3.8-27b-code", "qwen3.8-27b-think"]
    assert {m["baseUrl"] for m in d_entries} == {"http://127.0.0.1:8080/v1"}
    assert d_entries[0]["generationConfig"]["samplingParams"]["temperature"] == 0.7
    assert d_entries[1]["generationConfig"]["samplingParams"]["temperature"] == 1.0
    assert direct["primaryModel"] == "qwen3.8-27b-code"

    one = json.loads(_render_real(
        "llm.client", src, {"local_host": "travelblock.local", "local_alias2": ""}, LINUX, tmp_path,
    ))
    o_entries = [m for m in one["modelProviders"]["openai"] if m["envKey"] == "LOCAL_LLAMA_API_KEY"]
    assert [m["id"] for m in o_entries] == ["qwen3.8-27b-code"]
    assert o_entries[0]["baseUrl"] == "http://travelblock.local:8080/v1"


def test_real_localllm_server_slot3_and_mmproj_defaults():
    bundles = manifest.load_bundles(REPO)
    b = bundles["localllm.server"]
    # slot 3 and the projectors are opt-in; defaults change nothing on existing boxes
    for name in ("model3_hf_repo", "model3_file", "model3_sha256", "model3_alias", "model3_args",
                 "model_mmproj_file", "model_mmproj_sha256", "model2_mmproj_file",
                 "model2_mmproj_sha256", "model3_mmproj_file", "model3_mmproj_sha256"):
        assert b.variables[name].default == ""


def test_real_localllm_config_template_slot3(tmp_path):
    src = "bundles/localllm.server/files/localllm-config.j2"
    single = _render_real("localllm.server", src, {}, DARWIN, tmp_path).decode()
    assert "MODEL3_ALIAS=\n" in single
    assert "MODEL3_ARGS=''\n" in single
    assert "MODEL3_MMPROJ_FILE=\n" in single

    three = _render_real(
        "localllm.server", src,
        {"model2_alias": "qwen3.8-27b-think",
         "model3_hf_repo": "ggml-org/Inkling-2-Mini-GGUF",
         "model3_file": "Inkling-2-Mini-IQ4_NL.gguf",
         "model3_alias": "inkling-2-mini",
         "model3_mmproj_file": "mmproj-Inkling-2-Mini-Q8_0.gguf",
         "model3_args": "spec-type=none reasoning-effort=low temp=1.0 top-p=1.0 top-k=0 min-p=0"},
        DARWIN, tmp_path,
    ).decode()
    assert "MODEL3_HF_REPO=ggml-org/Inkling-2-Mini-GGUF\n" in three
    assert "MODEL3_FILE=Inkling-2-Mini-IQ4_NL.gguf\n" in three
    assert "MODEL3_ALIAS=inkling-2-mini\n" in three
    assert "MODEL3_MMPROJ_FILE=mmproj-Inkling-2-Mini-Q8_0.gguf\n" in three
    assert "MODEL3_ARGS='spec-type=none reasoning-effort=low temp=1.0 top-p=1.0 top-k=0 min-p=0'\n" in three


def test_real_llm_client_inkling_rows_and_third_direct_alias(tmp_path):
    import json

    bundles = manifest.load_bundles(REPO)
    assert bundles["llm.client"].variables["local_alias3"].default == ""

    claude = json.loads(_render_real("llm.client", "bundles/llm.client/files/claude-settings.json.j2", {}, LINUX, tmp_path))
    assert "inkling-klaus" in [o["model"] for o in claude["modelPicker"]["options"]]

    qsrc = "bundles/llm.client/files/qwen-settings.json.j2"
    qwen = json.loads(_render_real("llm.client", qsrc, {}, LINUX, tmp_path))
    ids = [p["id"] for p in qwen["modelProviders"]["openai"]]
    assert "inkling-klaus" in ids and "inkling-2-mini" not in ids

    direct = json.loads(_render_real(
        "llm.client", qsrc,
        {"local_host": "127.0.0.1", "local_alias3": "inkling-2-mini"}, DARWIN, tmp_path))
    ids = [p["id"] for p in direct["modelProviders"]["openai"]]
    assert ids[-3:] == ["qwen3.8-27b-code", "qwen3.8-27b-think", "inkling-2-mini"]
    assert direct["modelProviders"]["openai"][-1]["baseUrl"] == "http://127.0.0.1:8080/v1"


def test_real_llm_client_opencode_template(tmp_path):
    import json

    src = "bundles/llm.client/files/opencode.json.j2"
    doc = json.loads(_render_real("llm.client", src, {}, LINUX, tmp_path))
    # rendered keys must equal `owns` exactly (installer rule)
    assert set(doc) == {"autoupdate", "share", "model", "small_model", "provider"}
    assert doc["autoupdate"] is False and doc["share"] == "disabled"
    assert doc["model"] == "llmrouter/auto"
    assert doc["small_model"] == "llmrouter/deepseek-flash"
    assert set(doc["provider"]) == {"llmrouter"}
    r = doc["provider"]["llmrouter"]
    assert r["npm"] == "@ai-sdk/openai-compatible"
    assert r["options"]["baseURL"] == "https://llmrouter.lab.gn.al/v1"
    assert r["options"]["headerTimeout"] == 1800000 and r["options"]["chunkTimeout"] == 1800000
    models = r["models"]
    for row in ("auto", "deepseek-flash", "qwen4-klaus", "qwen4-minerva", "inkling-klaus", "claude-sonnet", "nova-micro"):
        assert models[row]["tool_call"] is True
    assert models["qwen4-klaus"]["limit"] == {"context": 262144, "output": 8192}
    # minerva's Qwen4 rows think since 2026-12-11 (plain = effort low, -think = high): 32768 output, both reasoning rows
    assert models["qwen4-minerva"]["limit"] == {"context": 500000, "output": 32768}
    assert models["qwen4-minerva-think"]["limit"] == {"context": 500000, "output": 32768}
    assert models["qwen4-minerva"]["reasoning"] is True and models["qwen4-minerva-think"]["reasoning"] is True
    assert "500k cw" in models["qwen4-minerva"]["name"] and "500k cw" in models["qwen4-minerva-think"]["name"]
    assert "256k cw" in models["qwen4-klaus"]["name"] and "256k cw" in models["qwen4-klaus-think"]["name"]
    # Mistral 5 Nano on minerva: text only (no projector fits beside the weights), thinks on both rows
    for row in ("mistral5-minerva", "mistral5-minerva-think"):
        assert models[row]["limit"] == {"context": 131072, "output": 32768}
        assert models[row]["reasoning"] is True and models[row]["attachment"] is False and models[row]["tool_call"] is True
        assert "128k cw" in models[row]["name"]
    assert models["inkling-klaus"]["attachment"] is True and models["inkling-klaus"]["reasoning"] is True
    assert models["qwen4-klaus"]["reasoning"] is False and "qwen-klaus" not in models

    direct = json.loads(_render_real(
        "llm.client", src,
        {"local_host": "127.0.0.1", "local_alias3": "inkling-2-mini", "default_model": "qwen4-klaus"},
        DARWIN, tmp_path))
    assert direct["model"] == "llmrouter/qwen4-klaus"

    # opencode_model moves OpenCode alone: it wins over default_model here and
    # leaves the Claude Code and qwen-code defaults where default_model put them
    own = {"opencode_model": "qwen4-minerva-think", "default_model": "deepseek-flash"}
    assert json.loads(_render_real("llm.client", src, own, LINUX, tmp_path))["model"] == "llmrouter/qwen4-minerva-think"
    claude = json.loads(_render_real(
        "llm.client", "bundles/llm.client/files/claude-settings.json.j2", own, LINUX, tmp_path))
    assert claude["env"]["ANTHROPIC_MODEL"] == "deepseek-flash"
    qwen = json.loads(_render_real(
        "llm.client", "bundles/llm.client/files/qwen-settings.json.j2", own, LINUX, tmp_path))
    assert qwen["primaryModel"] == "deepseek-flash"
    local = direct["provider"]["local"]
    assert local["options"]["baseURL"] == "http://127.0.0.1:8080/v1"
    assert local["options"]["headerTimeout"] == 1800000
    assert list(local["models"]) == ["qwen3.8-27b-code", "qwen3.8-27b-think", "inkling-2-mini"]
    assert local["models"]["qwen3.8-27b-code"]["limit"]["context"] == 32768


def test_real_localllm_server_slots45_and_shards_defaults():
    bundles = manifest.load_bundles(REPO)
    b = bundles["localllm.server"]
    # slots 4/5 and the multi-part keys are opt-in; defaults change nothing on existing boxes
    for name in ("model4_hf_repo", "model4_file", "model4_sha256", "model4_alias", "model4_args",
                 "model5_hf_repo", "model5_file", "model5_sha256", "model5_alias", "model5_args",
                 "model4_mmproj_file", "model4_mmproj_sha256", "model5_mmproj_file", "model5_mmproj_sha256",
                 "model_hf_dir", "model_shards", "model2_hf_dir", "model2_shards", "model3_hf_dir",
                 "model3_shards", "model4_hf_dir", "model4_shards", "model5_hf_dir", "model5_shards",
                 "wired_limit_mb"):
        assert b.variables[name].default == "", name


def test_real_localllm_config_template_slots45_shards(tmp_path):
    src = "bundles/localllm.server/files/localllm-config.j2"
    single = _render_real("localllm.server", src, {}, DARWIN, tmp_path).decode()
    for line in ("MODEL4_ALIAS=\n", "MODEL5_ALIAS=\n", "MODEL4_ARGS=''\n", "MODEL5_ARGS=''\n",
                 "MODEL4_MMPROJ_FILE=\n", "MODEL_HF_DIR=\n", "MODEL_SHARDS=''\n", "MODEL5_SHARDS=''\n",
                 "WIRED_LIMIT_MB=\n"):
        assert line in single, line
    wired = _render_real("localllm.server", src, {"wired_limit_mb": "31744"}, DARWIN, tmp_path).decode()
    assert "WIRED_LIMIT_MB=31744\n" in wired

    shard = "Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf:419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4"
    five = _render_real(
        "localllm.server", src,
        {"model2_alias": "qwen3.8-27b-think",
         "model3_hf_repo": "ggml-org/Inkling-2-Mini-GGUF", "model3_file": "Inkling-2-Mini-IQ4_NL.gguf",
         "model3_alias": "inkling-2-mini",
         "model4_hf_repo": "unsloth/Qwen4-35B-A3B-GGUF", "model4_hf_dir": "UD-IQ4_XS",
         "model4_file": "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf", "model4_shards": shard,
         "model4_alias": "qwen4-35b-a3b-code", "model4_mmproj_file": "mmproj-BF16.gguf",
         "model4_args": "reasoning=off temp=0.7 override-tensor=per_layer_token_embd=CPU",
         "model5_hf_repo": "unsloth/Qwen4-35B-A3B-GGUF", "model5_hf_dir": "UD-IQ4_XS",
         "model5_file": "Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf", "model5_shards": shard,
         "model5_alias": "qwen4-35b-a3b-think", "model5_args": "reasoning-effort=low temp=1.0"},
        DARWIN, tmp_path,
    ).decode()
    assert "MODEL4_HF_REPO=unsloth/Qwen4-35B-A3B-GGUF\n" in five
    assert "MODEL4_HF_DIR=UD-IQ4_XS\n" in five
    assert "MODEL4_FILE=Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf\n" in five
    assert "MODEL4_SHARDS='" + shard + "'\n" in five
    assert "MODEL4_ALIAS=qwen4-35b-a3b-code\n" in five
    assert "MODEL4_MMPROJ_FILE=mmproj-BF16.gguf\n" in five
    assert "MODEL4_ARGS='reasoning=off temp=0.7 override-tensor=per_layer_token_embd=CPU'\n" in five
    assert "MODEL5_ALIAS=qwen4-35b-a3b-think\n" in five
    assert "MODEL5_ARGS='reasoning-effort=low temp=1.0'\n" in five
    assert "MODEL5_SHARDS='" + shard + "'\n" in five


def test_real_localllm_server_slots67(tmp_path):
    bundles = manifest.load_bundles(REPO)
    b = bundles["localllm.server"]
    # slots 6/7 (gear localllm 1.7.0) are opt-in; defaults change nothing on existing boxes
    for n in (6, 7):
        for key in ("hf_repo", "file", "sha256", "alias", "args", "hf_dir", "shards", "mmproj_file", "mmproj_sha256"):
            assert b.variables["model%d_%s" % (n, key)].default == "", (n, key)
    src = "bundles/localllm.server/files/localllm-config.j2"
    empty = _render_real("localllm.server", src, {}, DARWIN, tmp_path).decode()
    for line in ("MODEL6_ALIAS=\n", "MODEL7_ALIAS=\n", "MODEL6_ARGS=''\n", "MODEL7_ARGS=''\n",
                 "MODEL6_MMPROJ_FILE=\n", "MODEL7_HF_DIR=\n", "MODEL7_SHARDS=''\n"):
        assert line in empty, line
    gguf = "NemoChonk-Nano-95B-A7B-Preview-UD-Q2_K_XL.gguf"
    sha = "fd09188dc98e3e33729367362be9d7287440c0c5a727de7b8f621d54efbad329"
    seven = _render_real(
        "localllm.server", src,
        {"model2_alias": "qwen4-35b-a3b-think",
         "model6_hf_repo": "unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF", "model6_file": gguf, "model6_sha256": sha,
         "model6_alias": "mistral5-nano",
         "model6_args": "spec-type=none reasoning-effort=low temp=1.0 top-p=1.0 top-k=0 min-p=0.005 ctx-size=131072",
         "model7_hf_repo": "unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF", "model7_file": gguf, "model7_sha256": sha,
         "model7_alias": "mistral5-nano-think",
         "model7_args": "spec-type=none reasoning-effort=high temp=1.0 top-p=1.0 top-k=0 min-p=0.005 ctx-size=131072"},
        DARWIN, tmp_path,
    ).decode()
    assert "MODEL6_HF_REPO=unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF\n" in seven
    assert "MODEL6_FILE=" + gguf + "\n" in seven and "MODEL6_SHA256=" + sha + "\n" in seven
    assert "MODEL6_ALIAS=mistral5-nano\n" in seven and "MODEL7_ALIAS=mistral5-nano-think\n" in seven
    assert "MODEL6_ARGS='spec-type=none reasoning-effort=low temp=1.0 top-p=1.0 top-k=0 min-p=0.005 ctx-size=131072'\n" in seven
    assert "MODEL7_ARGS='spec-type=none reasoning-effort=high temp=1.0 top-p=1.0 top-k=0 min-p=0.005 ctx-size=131072'\n" in seven
    assert "MODEL6_MMPROJ_FILE=\n" in seven


def test_real_llm_client_qwen4_and_ergo_rows_and_direct_aliases_45(tmp_path):
    import json

    bundles = manifest.load_bundles(REPO)
    assert bundles["llm.client"].variables["local_alias4"].default == ""
    assert bundles["llm.client"].variables["local_alias5"].default == ""

    claude = json.loads(_render_real("llm.client", "bundles/llm.client/files/claude-settings.json.j2", {}, LINUX, tmp_path))
    by_model = {o["model"]: o for o in claude["modelPicker"]["options"]}
    for m in ("qwen4-klaus", "qwen4-klaus-think", "ergo"):
        assert m in by_model and "behavesAs" not in by_model[m], m

    qsrc = "bundles/llm.client/files/qwen-settings.json.j2"
    qwen = json.loads(_render_real("llm.client", qsrc, {}, LINUX, tmp_path))
    by_id = {p["id"]: p for p in qwen["modelProviders"]["openai"]}
    assert by_id["qwen4-klaus"]["generationConfig"]["contextWindowSize"] == 262144
    assert by_id["qwen4-klaus-think"]["generationConfig"]["contextWindowSize"] == 262144
    assert by_id["ergo"]["generationConfig"]["contextWindowSize"] == 1000000
    assert by_id["ergo"]["generationConfig"]["samplingParams"]["max_tokens"] == 32768

    direct = json.loads(_render_real(
        "llm.client", qsrc,
        {"local_host": "127.0.0.1", "local_alias3": "inkling-2-mini",
         "local_alias4": "qwen4-35b-a3b-code", "local_alias5": "qwen4-35b-a3b-think"}, DARWIN, tmp_path))
    d_entries = [p for p in direct["modelProviders"]["openai"] if p["envKey"] == "LOCAL_LLAMA_API_KEY"]
    assert [p["id"] for p in d_entries] == ["qwen3.8-27b-code", "qwen3.8-27b-think", "inkling-2-mini",
                                             "qwen4-35b-a3b-code", "qwen4-35b-a3b-think"]
    assert d_entries[3]["generationConfig"]["samplingParams"]["temperature"] == 0.7
    assert d_entries[4]["generationConfig"]["samplingParams"]["top_p"] == 0.95

    osrc = "bundles/llm.client/files/opencode.json.j2"
    oc = json.loads(_render_real("llm.client", osrc, {}, LINUX, tmp_path))
    models = oc["provider"]["llmrouter"]["models"]
    assert models["qwen4-klaus"]["attachment"] is True and models["qwen4-klaus"]["reasoning"] is False
    assert models["qwen4-klaus"]["limit"] == {"context": 262144, "output": 8192}
    assert models["qwen4-klaus-think"]["reasoning"] is True
    assert models["ergo"]["limit"] == {"context": 1000000, "output": 32768}
    assert models["ergo"]["reasoning"] is True and models["ergo"]["attachment"] is False
    oc_direct = json.loads(_render_real(
        "llm.client", osrc,
        {"local_host": "127.0.0.1", "local_alias3": "inkling-2-mini",
         "local_alias4": "qwen4-35b-a3b-code", "local_alias5": "qwen4-35b-a3b-think"}, DARWIN, tmp_path))
    local = oc_direct["provider"]["local"]["models"]
    assert list(local) == ["qwen3.8-27b-code", "qwen3.8-27b-think", "inkling-2-mini",
                           "qwen4-35b-a3b-code", "qwen4-35b-a3b-think"]
    assert local["qwen4-35b-a3b-code"]["attachment"] is True and local["qwen4-35b-a3b-code"]["reasoning"] is False
