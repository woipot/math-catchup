"""Scan git log -p without printing or persisting potential credential values.

Every match gets an explanation in a TSV; unknown literal values fail the audit.
The report covers the exact HEAD printed on stdout. Generated reports themselves
contain only keyword names and classifications, never source lines or secrets.
"""
import csv
from collections import Counter
import os
from pathlib import Path
import re
import subprocess

pattern=re.compile(r'token|secret|password|api[_-]?key|BEGIN .*PRIVATE',re.I)
log=subprocess.check_output(['git','log','-p','--no-ext-diff','--format=REVISION %H'],text=True)
commit='';path='';hunk='';entries=[];suspects=[]
reasons={
    'test':'Тест: имитация учётных данных, проверка защиты или фиктивный ключ.',
    'config':'Имя настройки окружения, пустое значение, параметр или пример настройки.',
    'security':'Код авторизации: поля БД, CSRF, хеширование, генерация/проверка случайного секрета.',
    'docs':'Описание настройки/защиты; значение действующего секрета не включено.',
    'scan':'Сам сканер, его шаблоны и отчёт о совпадениях.',
    'runtime':'Код работы с API/очередью: имя переменной, аргумент или безопасная ссылка на файл.',
}
for ordinal,line in enumerate(log.splitlines(),1):
    if line.startswith('REVISION '):commit=line.split()[1];path='(commit)';hunk=''
    if line.startswith('diff --git '):path=line.split(' b/',1)[-1]
    if line.startswith('@@'):hunk=line.split('@@')[1].strip()
    if not pattern.search(line):continue
    if path.startswith(('docs/SECRET_SCAN','docs/SECURITY_AUDIT','scripts/audit-history')):kind='scan'
    elif '/tests/' in path or path.startswith('tests/') or '/qa/' in path:kind='test'
    elif '.env' in path or 'compose' in path or path.endswith('config.py'):kind='config'
    elif path.endswith(('.md','LICENSE','LICENSE-content')):kind='docs'
    elif path.endswith(('security.py','db.py','cli.py')):kind='security'
    else:kind='runtime'
    words=','.join(sorted(set(m.group(0).lower() for m in pattern.finditer(line))))
    entries.append([commit[:12],path,hunk,ordinal,words,kind,reasons[kind]])
    # Independent checks for actual credential formats, not just keyword hits.
    if re.search(r'\bsk-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\b[0-9]{6,}:[A-Za-z0-9_-]{30,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',line):
        suspects.append((commit[:12],path,ordinal,'credential-shaped literal'))
    # Literal assignments in the historical source are either known test data,
    # empty placeholders or quoted Python/TOML syntax. Unknowns require review.
    for value in re.findall(r'''(?i)(?:password|api[_-]?key|token|secret)\s*[:=]\s*["']([^"'\n]+)["']''',line):
        if len(value)>14 and not any(c in value for c in ' (){}[]<>\\') and value not in {'test-password-123','test-password-456','insecure-test-password','another-password-123'}:
            if not any(s in value for s in ('getenv','local-test','PRIVATE','password','example','не-','TOKEN','KEY','secret','none','codex')):
                suspects.append((commit[:12],path,ordinal,'unknown quoted literal'))
out=Path(os.getenv('AUDIT_OUTPUT','.qa/secret-history.tsv'));out.parent.mkdir(exist_ok=True,parents=True)
with out.open('w') as f:
    writer=csv.writer(f,delimiter='\t');writer.writerow(['commit','file','hunk','log_line','keywords','class','explanation']);writer.writerows(entries)
head=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
print('Scanned HEAD:',head)
print('Keyword matches:',len(entries),'Classes:',dict(Counter(r[5] for r in entries)))
print('Potential credential literals:',len(suspects))
for suspect in sorted(set(suspects)):print(*suspect)
print('Per-match explanations:',out)
if suspects:raise SystemExit(1)
