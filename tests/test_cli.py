import json
import main


def test_cli_official_import(monkeypatch, tmp_path, state):
    output = tmp_path / 'deck.json'
    monkeypatch.setattr('sys.argv', ['main.py', '--import-deck', 'turziW-cHLVVq-ydvpHm', '--output', str(output)])
    monkeypatch.setattr('src.website.import_website', lambda *args: state)
    assert main.main() == 0
    assert json.loads(output.read_text(encoding='utf-8')) == state.to_dict()


def test_cli_import_error_diagnostics(monkeypatch, tmp_path):
    output = tmp_path / 'error.json'
    monkeypatch.setattr('sys.argv', ['main.py', '--import-deck', 'turziW-cHLVVq-ydvpHm', '--output', str(output)])
    def fail(*args):
        raise FileNotFoundError(2, 'No such file or directory')
    monkeypatch.setattr('src.website.import_website', fail)
    assert main.main() == 2
    error = json.loads(output.read_text(encoding='utf-8'))
    assert 'Errno 2' in error['error']
    assert 'FileNotFoundError' in error['traceback']
