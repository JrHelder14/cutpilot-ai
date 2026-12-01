"""Copia um manifesto revisável para uma pasta nova em output/, sem histórico Git."""
import argparse
from pathlib import Path, PurePosixPath
import shutil

ROOT = Path(__file__).resolve().parent.parent
DENIED_PARTS = {'.git', '.venv', 'oauth', 'output', 'input', '__pycache__', 'models', 'modelos'}
DENIED_SUFFIXES = {'.mp4', '.mkv', '.webm', '.mov', '.mp3', '.wav', '.onnx', '.gguf', '.sqlite', '.sqlite3', '.db', '.log', '.pem', '.key'}
DENIED_NAMES = {'.env', '.netrc', '_netrc', 'context.md', 'roadmap.md', 'agents.md', 'historico_experimental.md'}


def export(destination, root=ROOT):
    root = Path(root).resolve()
    destination = Path(destination).resolve()
    if not destination.is_relative_to(root / 'output') or destination == root / 'output':
        raise ValueError('Escolha uma pasta nova dentro de output/.')
    if destination.exists():
        raise ValueError('O destino já existe; nada será sobrescrito.')
    lines = (root / 'public_manifest.txt').read_text(encoding='utf-8').splitlines()
    entries = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        item = PurePosixPath(line)
        name = item.name.lower()
        if (item.is_absolute() or '..' in item.parts or any(part.lower() in DENIED_PARTS for part in item.parts)
            or item.suffix.lower() in DENIED_SUFFIXES or name in DENIED_NAMES
            or (name.startswith('.env.') and name != '.env.example')
            or 'token' in name or name.startswith(('credentials', 'client_secret', 'service-account'))):
            raise ValueError('Manifesto contém caminho não permitido.')
        source = root.joinpath(*item.parts)
        if not source.is_file() or not source.resolve().is_relative_to(root) or any(p.is_symlink() for p in (source, *source.parents) if p != root):
            raise ValueError('Arquivo do manifesto ausente ou não seguro.')
        entries.append((source, item))
    if not entries or len({str(item) for _, item in entries}) != len(entries):
        raise ValueError('Manifesto vazio ou com caminhos repetidos.')
    destination.mkdir(parents=True)
    for source, item in entries:
        target = destination.joinpath(*item.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    (destination / 'output').mkdir()
    return len(entries)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Prepara cópia candidata sem histórico e sem dados locais.')
    parser.add_argument('destino', help='Pasta nova dentro de output/')
    args = parser.parse_args()
    try:
        print(f'{export(args.destino)} arquivos copiados; revise antes de compartilhar.')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Exportação interrompida: {exc}\n')
