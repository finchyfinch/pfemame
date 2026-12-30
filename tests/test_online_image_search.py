"""Online image search: what is asked for, how titles are matched, and what happens when a provider refuses."""
import json

import pytest

import online_image_search as search_module
from online_image_search import SystemContext


def answers(monkeypatch, results):
    """Stand in for the network.  Returns the list of (url, headers) that were asked for."""
    asked = []

    def http(url, timeout=0, method='GET', referer=None, extra_headers=None):
        asked.append(url)
        if 'i.js' in url:
            return json.dumps(results).encode(), 200
        if url.startswith('https://duckduckgo.com/'):
            return b'<script>vqd="4-123";</script>', 200
        raise IOError('404')

    monkeypatch.setattr(search_module, '_http', http)
    return asked


def test_does_not_claim_to_be_a_browser():
    assert search_module.USER_AGENT.startswith('pfeMAME') and 'Mozilla' not in search_module.USER_AGENT


def test_web_results(monkeypatch):
    asked = answers(monkeypatch, {'results': [{'image': 'https://a.org/a.png', 'thumbnail': 'https://t.org/a'}, {}]})
    found = search_module.search('galaga', 'Galaga (Namco rev. B)', 'Snapshots')
    assert [c.full_url for c in found] == ['https://a.org/a.png']
    assert any('q=Galaga+arcade+gameplay+screenshot&vqd=4-123' in url for url in asked)


def test_refusal_is_logged(monkeypatch):
    answers(monkeypatch, {'error': 'no'})
    with pytest.raises(IOError):
        search_module.duckduckgo_candidates('galaga')

    class Log:
        lines = []

        def warning(self, text):
            self.lines.append(text)

    assert search_module.search('galaga', 'Galaga', 'Snapshots', Log()) == []
    assert any('duckduckgo' in line and 'refused' in line for line in Log.lines)


@pytest.mark.parametrize('machine, software_list, name', [
    ('spec128', 'spectrum_cass', 'Sinclair ZX Spectrum'), ('a500n', 'amiga_flop', 'Commodore Amiga'),
    ('inves', 'spectrum_cass', 'Sinclair ZX Spectrum'), ('x1', 'x1_cass', 'X1')])
def test_relatives_of_a_system(machine, software_list, name):
    assert SystemContext(machine, 'X1 (CZ-800C)', software_list).search_name() == name


def test_similar_titles_best_first():
    files = ['Batman Returns.png', 'Return of Batman.png', 'Batmania.png', 'Batman (1986)(Ocean).png']
    index = {search_module._normalise_title(f): [f] for f in files}
    found = search_module._index_candidates(index, 'Batman', 'repo', 'folder', 9)
    assert [c.title for c in found] == ['Batman (1986)(Ocean)', 'Batman Returns', 'Return of Batman']
