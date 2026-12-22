import engine.llm as llm


def test_complete_marks_replay_cache_response(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.delenv("LLM_CACHE", raising=False)
    key = llm._cache_key("system", "user")
    (tmp_path / f"{key}.txt").write_text("cached reply", encoding="utf-8")

    response = llm.complete("system", "user")
    assert response == "cached reply"
    assert response.from_cache is True


def test_complete_marks_provider_response_as_not_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(llm, "_call_provider", lambda system, user: "live reply")
    monkeypatch.delenv("LLM_CACHE", raising=False)

    response = llm.complete("system", "user")
    assert response == "live reply"
    assert response.from_cache is False
