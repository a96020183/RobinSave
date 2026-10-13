"""Prepare reviewable local deliverables. Does not publish or submit anything."""
import hashlib
import json
import subprocess
import shutil
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'submission'
RESULTS = ROOT / 'evaluation' / 'results'

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')

def valid_link(value, hosts):
    parsed = urlsplit(value)
    return parsed.scheme == 'https' and parsed.hostname in hosts and len(parsed.path) > 1

def archive(path, entries):
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for src, name in entries:
            assert src.is_file(), str(src)
            assert '..' not in Path(name).parts
            z.write(src, name)
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(set(z.namelist()))

config_file = OUT / 'config.json'
if not config_file.is_file():
    config_file = OUT / 'config.example.json'
config = json.loads(config_file.read_text(encoding='utf-8'))
if (ROOT / 'models' / 'manifest.json').is_file():
    shutil.copyfile(ROOT / 'models' / 'manifest.json', RESULTS / 'model_manifest.json')
else:
    assert (RESULTS / 'model_manifest.json').is_file(), 'Missing reproducibility manifest'
required = ['RobinSave_StageI_EN.pptx', 'RobinSave_StageI_EN.pdf',
            'RobinSave_StageI_Demo_EN.mp4', 'RobinSave_StageI_Demo_EN.srt',
            'Demo_Narration_EN.txt', 'Form_Text_EN.txt']
for name in required:
    assert (OUT / name).is_file() and (OUT / name).stat().st_size > 0, name

deck = json.loads((RESULTS / 'deck_render_audit.json').read_text(encoding='utf-8'))
video = json.loads((RESULTS / 'video_manifest.json').read_text(encoding='utf-8'))
video_render = json.loads((RESULTS / 'video_render_audit.json').read_text(encoding='utf-8'))
checks = json.loads((RESULTS / 'prototype_acceptance.json').read_text(encoding='utf-8'))
voice = json.loads((RESULTS / 'voice_acceptance.json').read_text(encoding='utf-8'))
assert deck['body_slides'] <= 20 and not deck['ppt_text_overflows'] and not deck['off_page_pdf_text']
assert video['under_180_seconds']
assert video_render['full_decode_passed'] and video_render['actual_duration_seconds'] < 180
assert all(x['passed'] for x in checks['checks'])
assert voice.get('passed', True)

# Deliberate source allowlist. No private documents, weights, venv, caches or raw footage.
root_files = ['.gitignore', 'README.md', 'NOTICE.txt', 'server.py', 'Start-Demo.ps1',
              'Finalize-Submission.ps1', 'AI_Assistance_Disclosure_EN.txt',
              'requirements-ai.txt', 'requirements-dev.txt', 'requirements-hailo.txt', 'validation_protocol.txt']
source = [(ROOT / name, name) for name in root_files]
for directory in ['prototype', 'evaluation', 'docs', 'backends', 'tests', 'kit']:
    for f in sorted((ROOT / directory).rglob('*')):
        if f.is_file() and '__pycache__' not in f.parts and f.suffix != '.pyc':
            if f.name == 'delivery_archive_audit.json':
                continue  # Audit refers to an outer archive, not the public source.
            source.append((f, f.relative_to(ROOT).as_posix()))
for f in sorted(list((ROOT / 'tools').glob('*.py')) + list((ROOT / 'tools').glob('*.ps1'))):
    source.append((f, f.relative_to(ROOT).as_posix()))
for name in ['sources.json', 'Form_Text_EN.txt', 'Form_CopyPaste_EN.txt']:
    source.append((OUT / name, 'submission/' + name))

# Source rebuild configuration is intentionally free of registration/contact information.
public_config = {k: v for k, v in config.items() if k not in ('contact_name', 'contact_email', 'contact_phone')}
public_config_file = ROOT / 'work' / 'public_config.json'
public_config_file.parent.mkdir(parents=True, exist_ok=True)
write_json(public_config_file, public_config)
source.append((public_config_file, 'submission/config.example.json'))
source_zip = ROOT / 'RobinSave_Repository_Upload.zip'
archive(source_zip, source)
names = [name for _, name in source]
assert not any(name.startswith(('private/', 'models/', '.venv/', 'work/')) for name in names)
EXPECTED_MP3 = 2 * len(json.loads(subprocess.run(['node', '-e', "process.stdout.write(JSON.stringify(require('./prototype/engine.js').allLines()))"],
                                               cwd=ROOT, check=True, capture_output=True, text=True, encoding='utf-8').stdout))
assert len([name for name in names if name.endswith('.mp3')]) == EXPECTED_MP3

gates = {
    'as_of': config['as_of'],
    'materials_prepared_locally': True,
    'deck_pages': deck['pdf_pages'],
    'demo_duration_seconds': video_render['actual_duration_seconds'],
    'github_url_configured': valid_link(config['github_url'], ('github.com', 'www.github.com')),
    'youtube_url_configured': valid_link(config['youtube_url'], ('youtube.com', 'www.youtube.com', 'youtu.be')),
    'repository_reviewer_access_verified': False,
    'video_unlisted_access_verified': False,
    'members_confirmed': bool(config['members_confirmed']),
    'team_member_count': len(config.get('members', [])),
    'entry_format_confirmed': config['entry_format'] in ('Global Online', 'Onsite'),
    'entry_format': config['entry_format'],
    'required_proposal_pdf_below_15_MB': (OUT / 'RobinSave_StageI_EN.pdf').stat().st_size < 15_000_000,
    'signed_all_member_authorization_pdf_available': False,
    'authorization_eligibility_questions_resolved': False,
    'registration_deadline': '2026-10-14 17:00 Asia/Taipei',
    'recommended_hardware_not_filed': 'UGen300 USB AI Accelerator',
    'UGen300_hardware_results_available': False,
    'participant_effectiveness_results_available': False,
    'submitted_to_organizer': False,
    'submission_receipt_available': False,
    'note': 'Local files are ready for review. Actual account links, team registration, terms and submission receipt remain external steps; no publication or submission was performed.'
}
write_json(OUT / 'submission_gates.json', gates)

manifest = {
    'project': 'RobinSave', 'as_of': config['as_of'], 'gates': gates,
    'source_archive': {'file': source_zip.name, 'bytes': source_zip.stat().st_size,
                       'sha256': digest(source_zip), 'entry_count': len(source)},
    'deliverables': [{'file': name, 'bytes': (OUT / name).stat().st_size,
                      'sha256': digest(OUT / name)} for name in required],
    'source_files': [{'file': name, 'bytes': src.stat().st_size, 'sha256': digest(src)}
                     for src, name in source],
    'source_exclusions': ['private/', 'models/weights', '.venv/', 'work/', '__pycache__/', 'raw capture footage'],
    'registration_requirements_verified': {
        'official_page': 'https://contest.bhuntr.com/tw/39jg9vimiynrhlksze/home/',
        'deadline': '2026-10-14 17:00 Asia/Taipei',
        'proposal_format': 'PDF only, max 15 MB',
        'authorization_format': 'one combined PDF, each member signs own form, max 15 MB',
        'hardware_choice': 'USB or M.2, fixed after submission',
        'inspection': 'public form read without filling personal data or submitting'
    },
    'packaging_checks': {'source_zip_crc_pass': True, 'unique_paths': True,
                         'synthetic_dialogue_mp3_files': EXPECTED_MP3, 'private_directory_excluded': True}
}
write_json(OUT / 'delivery_manifest.json', manifest)
first_guide = ROOT / '_先看這份.txt'
delivery = [(first_guide if first_guide.is_file() else ROOT / 'README.md',
             '_先看這份.txt' if first_guide.is_file() else 'README.md'),
            (source_zip, '02_source/' + source_zip.name)]
for name in required + ['Form_CopyPaste_EN.txt', 'sources.json', 'submission_gates.json', 'delivery_manifest.json']:
    delivery.append((OUT / name, '01_submission/' + name))
for f in sorted((ROOT / 'private').glob('*')):
    if not f.is_file() or (f.suffix not in ('.txt', '.docx', '.pdf')):
        continue
    # Only the downloaded blank official forms can be included as PDF/DOCX.
    if f.suffix in ('.docx','.pdf') and not f.name.startswith('ASUS_Authorization_Official_Blank.'):
        continue
    delivery.append((f, '03_private_guidance/' + f.name))
delivery_zip = ROOT / 'RobinSave_ASUS_StageI_Submission.zip'
archive(delivery_zip, delivery)
write_json(RESULTS / 'delivery_archive_audit.json', {
    'file': delivery_zip.name, 'bytes': delivery_zip.stat().st_size,
    'sha256': digest(delivery_zip), 'entry_count': len(delivery), 'crc_pass': True,
    'includes_internal_guidance': True, 'upload_this_whole_zip_to_github': False,
    'submitted_to_organizer': False
})
print(json.dumps({'source_zip': source_zip.name, 'source_entries': len(source),
                  'delivery_zip': delivery_zip.name, 'delivery_bytes': delivery_zip.stat().st_size,
                  'gates': gates}, ensure_ascii=False, indent=2))
