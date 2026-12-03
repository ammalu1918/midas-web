import pytest
from test_reports_api import HEADERS, signed_in


@pytest.mark.parametrize("sym", ["abcdefg", "ABCDEFGH"])
def test_valid_symbol_up_to_8_letters_accepted(sym: str) -> None:
    client, _, agent = signed_in()
    resp = client.post("/api/reports/ticker", json={"ticker": sym}, headers=HEADERS)
    assert resp.status_code == 202
    assert agent.sends[-1] == {"tickers": [sym.upper()]}
