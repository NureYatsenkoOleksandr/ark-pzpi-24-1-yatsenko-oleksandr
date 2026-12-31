"""Pure algorithms: no database is needed."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.models import EventKind, Severity
from app.services import acts, llm
from app.services.detection import opening_episodes, shock_episodes, temperature_episodes
from app.services.settings import SPECS

CONFIG = {k: s.default for k, s in SPECS.items()}
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def test_shocks_merge_and_severity():
    episodes = shock_episodes(
        [(at(0), 5.0), (at(60), 8.0), (at(500), 13.0), (at(501), 4.9)], 5, CONFIG
    )
    assert [(e.count, e.peak, e.severity) for e in episodes] == [
        (2, 8.0, Severity.major),
        (1, 13.0, Severity.critical),
    ]


def test_shock_order_does_not_matter():
    data = [(at(0), 6.0), (at(30), 7.0), (at(300), 9.0)]
    assert shock_episodes(data, 5, CONFIG) == shock_episodes(reversed(data), 5, CONFIG)


def test_temperature_grace_and_return_to_range():
    data = [(at(0), 9), (at(300), 9), (at(600), 5), (at(900), 9), (at(1200), 11), (at(1500), 9)]
    episodes = temperature_episodes(data, 2, 8, CONFIG)
    assert [(e.started_at, e.ended_at, e.peak, e.severity) for e in episodes] == [
        (at(900), at(1500), 11, Severity.major)
    ]


def test_temperature_below_minimum_uses_low_limit():
    (episode,) = temperature_episodes([(at(0), -4), (at(600), 1)], 2, 8, CONFIG)
    assert (episode.peak, episode.limit, episode.severity) == (-4, 2, Severity.critical)


def test_temperature_long_silence_splits_episode():
    assert temperature_episodes([(at(0), 9), (at(3700), 9)], 2, 8, CONFIG) == []


def test_opening_only_while_sealed():
    events = [
        (at(10), EventKind.open),
        (at(20), EventKind.close),
        (at(110), EventKind.open),
        (at(120), EventKind.close),
        (at(210), EventKind.open),
    ]
    episodes = opening_episodes(events, [(at(0), at(100)), (at(200), None)])
    assert [e.started_at for e in episodes] == [at(10), at(210)]


FACTS = {
    "претензія": 3,
    "відправлення": "PPABC",
    "вручено": "2026-01-02 10:00:00 UTC",
    "порушення": [
        {
            "id": 41,
            "вид": "удар",
            "тяжкість": "критичне",
            "початок": "2026-01-01 10:00:00 UTC",
            "кінець": "2026-01-01 10:00:00 UTC",
            "відповідальний": "Альфа",
            "кількість_подій": 1,
            "пікове_значення": "13.2 g",
            "межа": "5.0 g",
        }
    ],
}


@pytest.mark.parametrize(
    "text,ok",
    [
        ("Зафіксовано удар [V41] силою 13,2 g за межі 5.0 g.", True),
        ("Зафіксовано удар [V41] силою 31.2 g.", False),
        ("Зафіксовано удар силою 13.2 g.", False),
        ("Удар [V41], а також відкривання [V42].", False),
    ],
)
def test_act_problems_are_found(text, ok):
    assert (acts.find_problem(text, FACTS) is None) is ok


def test_template_passes_own_check():
    assert acts.find_problem(acts.fill_template(FACTS), FACTS) is None


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500),
        httpx.Response(200, text="не JSON"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"content": '{"act": ""}'}}]}),
    ],
)
def test_llm_failures_become_llm_error(response, monkeypatch):
    monkeypatch.setattr(llm.get_settings(), "llm_base_url", "http://llm.test/v1")
    with pytest.raises(llm.LlmError):
        llm.generate_act(FACTS, httpx.MockTransport(lambda _: response))
