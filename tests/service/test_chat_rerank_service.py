from service.chat_rerank_service import ChatRerankService, RerankCandidate, build_prompt, validate
from utils.llm_client import LlmError


class FakeLlm:
    def __init__(self, answer=None, error=False, enabled=True):
        self.answer, self.error, self.enabled = answer, error, enabled
        self.prompts = []

    def chat_json(self, system, user, schema, schema_name="result", max_tokens=200):
        self.prompts.append(user)
        if self.error:
            raise LlmError("indisponible")
        return self.answer


def candidates(n=8):
    return [RerankCandidate(i, f"Film {i}", 2000 + i, ["Comédie"], f"Résumé du film {i}.") for i in range(1, n + 1)]


def test_validate_keeps_only_known_unique_ids_with_reason():
    raw = {"choix": [{"id": 3, "raison": "drôle"}, {"id": 99, "raison": "inventé"}, {"id": 3, "raison": "doublon"},
                     {"id": 4, "raison": ""}, {"id": 5, "raison": "se passe à Rome"}]}
    assert validate(raw, [1, 2, 3, 4, 5], 5) == [(3, "Drôle"), (5, "Se passe à Rome")]


def test_validate_truncates_long_reasons():
    raw = {"choix": [{"id": 1, "raison": "mot " * 100}]}
    (_, reason), = validate(raw, [1], 5)
    assert len(reason) <= 141 and reason.endswith("…")


def test_prompt_contains_request_and_candidates_but_no_user_id():
    prompt = build_prompt("une comédie hors de France", candidates(2))
    assert "une comédie hors de France" in prompt and "id 1 | Film 1 (2001)" in prompt and "Résumé du film 2" in prompt


def test_rerank_returns_choices():
    llm = FakeLlm({"choix": [{"id": i, "raison": f"raison {i}"} for i in (6, 2, 7, 1, 3)]})
    picked = ChatRerankService(llm).rerank("demande", candidates(), 5)
    assert [i for i, _ in picked] == [6, 2, 7, 1, 3]


def test_rerank_falls_back_on_error_or_too_few_valid():
    assert ChatRerankService(FakeLlm(error=True)).rerank("demande", candidates(), 5) is None
    llm = FakeLlm({"choix": [{"id": 1, "raison": "ok"}, {"id": 42, "raison": "inventé"}]})
    assert ChatRerankService(llm).rerank("demande", candidates(), 5) is None


def test_rerank_disabled_does_not_call_llm():
    llm = FakeLlm({"choix": []})
    assert ChatRerankService(llm, enabled=False).rerank("demande", candidates(), 5) is None
    assert ChatRerankService(FakeLlm(enabled=False)).enabled is False
    assert llm.prompts == []
