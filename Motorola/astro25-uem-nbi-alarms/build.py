"""Assembles the Zabbix 7.4 template 'Astro25 UEM NBI Alarms' from the preprocessing
scripts, generates genuine UUIDv4 ids, validates the YAML, cross-checks every item key
referenced by a trigger, and writes macros.json for test.js (single source of defaults)."""
import json
import re
import uuid
from pathlib import Path

import yaml

HERE = Path(__file__).parent
TEMPLATE = 'Astro25 UEM NBI Alarms'
RAW_KEY = 'snmptrap.fallback'
ALARM_KEY = 'astro.nbi.alarm'
PROMOTED_KEY = 'astro.nbi.promoted'
FEED_KEY = 'astro.nbi.feed'

# Macro defaults. Values are pasted verbatim into the scripts inside /^(?:...)$/ regex
# literals, so they are regexes, anchored, and must not contain a forward slash.
MACROS = [
    ('{$ASTRO.NBI.PROMOTE.EVENTID}',
     r'(Transient\.)?.*common_application_fault\.199',
     'Regex (full match) on nbiEventId. Informational events (nbiEventType 256) whose '
     'event id matches are treated as alarms on the "promoted" trigger. Default promotes '
     '"Unable to get Zone Information" (Transient.<app>_common_application_fault.199). '
     'Alternatives with |. No forward slashes.'),
    ('{$ASTRO.NBI.SUPPRESS.DEVICE}',
     '',
     'Regex (full match) on the managed resource FQDN. Alarms from matching devices are '
     'dropped from the alarm and promoted streams (still visible in the decoded feed). '
     'Empty = suppress nothing. Example: z001dmzfw01\\.zone1|.*\\.site99\\.zone1'),
    ('{$ASTRO.NBI.SUPPRESS.EVENTID}',
     '',
     'Regex (full match) on nbiEventId. Matching alarms are dropped from the alarm and '
     'promoted streams. Empty = suppress nothing. Example: port\\.5[23]'),
    ('{$ASTRO.NBI.SEVERITY.OVERRIDE}',
     '.*FAILSOFT.*=1;.*SITE TRUNKING.*=1;.*WIDE TRUNKING.*=6',
     'Severity override by alarm message text: "<regex>=<sev>;<regex>=<sev>", full match, '
     'case-insensitive, first hit wins. 1 = Disaster trigger, 6 = treat as a Clear for the '
     'entity. Never applied to UEM Clears. Default per Nyx 2026-09-05: Failsoft and Site '
     'Trunking are Disaster whatever the UEM says, Wide Trunking closes the site problem. '
     'No backslashes; use . or [.].'),
    ('{$ASTRO.NBI.SITE.ALIASES}',
     '',
     'Site for UEM managed resources whose friendly name carries no site in any trap field. '
     '"<Managed Resource>=<site>" pairs separated by ";", exact match on the name. '
     'Example: Purdue Mtn=site50;Cheat Mtn=site22. Sites are otherwise resolved from '
     '"siteNN" / "Site Link NN" in the device, entity name, entity id or source device, '
     'then the second FQDN label, else "unknown". No quotes.'),
    ('{$ASTRO.NBI.PROMOTED.TTL}',
     '1h',
     'Promoted informational events never receive a UEM Clear. All open promoted problems '
     'close once no promoted event has arrived for this long (nodata recovery).'),
]


UUIDS_FILE = HERE / 'uuids.json'
_uuids = json.loads(UUIDS_FILE.read_text(encoding='utf-8')) if UUIDS_FILE.exists() else {}


def uid(key):
    """Stable uuid per object so a rebuild re-imports as an update of the same template.
    Known keys come from uuids.json (committed); a new object gets a v4 id that is then
    recorded there. Never regenerate ids for existing keys - Zabbix matches on them."""
    if key not in _uuids:
        _uuids[key] = uuid.uuid4().hex
    return _uuids[key]


def js(name):
    """Script source as embedded in the template. The two problem streams share the site
    resolver, which is prepended so each item stays a single self-contained script."""
    src = (HERE / name).read_text(encoding='utf-8')
    if name in ('alarm-stream.js', 'promoted-stream.js'):
        src = (HERE / 'site.js').read_text(encoding='utf-8') + '\n' + src
    return src


# Field order produced by the alarm / promoted streams:
#   1 sev | 2 sevName | 3 category | 4 entity | 5 eventId | 6 device | 7 entityName | 8 text | 9 site
def field(n):
    """Regex capturing pipe-delimited field n of a stream value."""
    return '^' + ''.join('[^|]*\\|' for _ in range(n - 1)) + '([^|]*)'


TAG_SEVERITY = field(2)
TAG_CATEGORY = field(3)
TAG_ENTITY = field(4)
TAG_EVENTID = field(5)
TAG_DEVICE = field(6)
# Site is resolved in preprocessing (site.js) and carried as field 9.
TAG_SITE = field(9)
# Problem name: "device|entityName|text" - pipe-delimited on purpose so ZabbixSip Alert and
# other consumers can split it (Nyx, 2026-09-04). Text capped so the name stays readable.
EVENT_NAME = '^' + ''.join('[^|]*\\|' for _ in range(5)) + '([^|]*)\\|([^|]*)\\|([^|]{0,160})'
EVENT_NAME_OUT = '\\1|\\2|\\3'


def regsub(pattern, out):
    return '{{ITEM.LASTVALUE1}.regsub("%s","%s")}' % (pattern, out)


def problem_tags():
    return [
        {'tag': 'nbi.category', 'value': regsub(TAG_CATEGORY, '\\1')},
        {'tag': 'nbi.device', 'value': regsub(TAG_DEVICE, '\\1')},
        {'tag': 'nbi.entity', 'value': regsub(TAG_ENTITY, '\\1')},
        {'tag': 'nbi.eventid', 'value': regsub(TAG_EVENTID, '\\1')},
        {'tag': 'nbi.severity', 'value': regsub(TAG_SEVERITY, '\\1')},
        {'tag': 'nbi.site', 'value': regsub(TAG_SITE, '\\1')},
        {'tag': 'scope', 'value': 'availability'},
    ]


SEVERITIES = [
    # uem sev, name,        zabbix priority   (mapping chosen by Nyx 2026-09-04)
    (1, 'CommFailure', 'DISASTER'),
    (2, 'Critical', 'DISASTER'),
    (3, 'Major', 'HIGH'),
    (4, 'Minor', 'AVERAGE'),
    (5, 'Warning', 'WARNING'),
]

DESCRIPTION = f"""\
Parses SNMPv3 traps forwarded by the Motorola Astro25 UEM NorthBound Interface
(USM user MotoNorth). Link to the host whose SNMP interface IP is the UEM trap
source address. Varbinds arrive under .1.3.6.1.4.1.161.3.10.105.x (NBI Developers
Guide MN005131A01-A, Table 5): .4 nbiEventId (UEM Identifier), .5 nbiEventType,
.6 nbiEntityId (failure object), .7 nbiEntityName, .8 managed resource FQDN,
.9 nbiSeverity, .13 nbiText.

Streams:
  {ALARM_KEY}     alarm categories only (nbiEventType 2 Communication, 4 Equipment,
                     11 QoS, 13 Security) minus the SUPPRESS macros. One problem per
                     alarm instance keyed on nbiEntityId; the UEM Clear (severity 6)
                     for the same entity closes it via trigger tag correlation.
  {PROMOTED_KEY}  informational events (256) promoted by {{$ASTRO.NBI.PROMOTE.EVENTID}}.
                     The UEM never clears these, so they close after
                     {{$ASTRO.NBI.PROMOTED.TTL}} of silence.
  {FEED_KEY}      every trap decoded, history only. Read this to find the eventId /
                     device strings for the macros.

ONE MANUAL STEP after import (Data collection -> Event correlation, cannot ship in
a template): rule "Astro25 NBI - drop repeated alarm", condition "Event tag pair:
old nbi.entity = new nbi.entity", operation "Close new event". A re-reported alarm
is then closed silently (no action fires) and the original problem keeps its
start time.

{{$ASTRO.NBI.SEVERITY.OVERRIDE}} re-grades alarms by message text (default: Failsoft and
Site Trunking -> Disaster, Wide Trunking -> Clear); nbi.severity keeps the UEM's value.

Problem names are "device|entityName|text" (pipe-delimited for alert consumers).
UEM subnet/group roll-up alarms ("At least one node in this subnet/group is in
failed state") are always dropped in preprocessing; they duplicate node alarms.

Tags on every problem for action conditions: nbi.site, nbi.device, nbi.entity,
nbi.eventid, nbi.category, nbi.severity. nbi.site is the site the alarm is ABOUT:
a core alarm "ZC Trunked Site Link 50.1" is tagged site50 like alarms from site 50
itself; friendly-named resources need {{$ASTRO.NBI.SITE.ALIASES}}; unresolved = "unknown".
"""


def stream_item(key, name, script, history, description):
    return {
        'uuid': uid('item:' + key),
        'name': name,
        'type': 'DEPENDENT',
        'key': key,
        'delay': '0',
        'history': history,
        'trends': '0',
        'value_type': 'TEXT',
        'description': description,
        'preprocessing': [{
            'type': 'JAVASCRIPT',
            'parameters': [js(script)],
            'error_handler': 'DISCARD_VALUE',
        }],
        'master_item': {'key': RAW_KEY},
        'tags': [{'tag': 'component', 'value': 'nbi'}],
    }


items = [
    {
        'uuid': uid('item:' + RAW_KEY),
        'name': 'NBI trap feed (raw)',
        'type': 'SNMP_TRAP',
        'key': RAW_KEY,
        'delay': '0',
        'history': '3d',
        'value_type': 'LOG',
        'description': 'Raw catch-all for every trap the UEM forwards northbound. '
                       'The dependent stream items are derived from it.',
        'tags': [{'tag': 'component', 'value': 'nbi'}],
    },
    stream_item(ALARM_KEY, 'NBI alarm stream', 'alarm-stream.js', '90d',
                'One value per alarm-category trap: '
                'sev|sevName|category|entity|eventId|device|entityName|text. '
                'The five severity triggers read this item.'),
    stream_item(PROMOTED_KEY, 'NBI promoted event stream', 'promoted-stream.js', '90d',
                'Informational events promoted to alarms by {$ASTRO.NBI.PROMOTE.EVENTID}. '
                'Same layout as the alarm stream with category "promoted".'),
    stream_item(FEED_KEY, 'NBI decoded feed (all traps, history only)', 'decoded-feed.js', '7d',
                'Every NBI trap decoded: category|sev|device|entity|eventId|text. '
                'Never triggers.'),
]

triggers = []
for sev, name, priority in SEVERITIES:
    triggers.append({
        'uuid': uid('trigger:Astro25 NBI ' + name),
        # find() on the last value; the stream starts with the numeric severity.
        'expression': f'find(/{TEMPLATE}/{ALARM_KEY},,"regexp","^{sev}[|]")=1',
        'recovery_mode': 'RECOVERY_EXPRESSION',
        'recovery_expression': f'find(/{TEMPLATE}/{ALARM_KEY},,"regexp","^6[|]")=1',
        # Export constant per ui/include/classes/import/validators/C74XmlValidator.php:
        # DISABLED | TAG_VALUE
        'correlation_mode': 'TAG_VALUE',
        'correlation_tag': 'nbi.entity',
        'name': f'Astro25 NBI {name}',
        'event_name': regsub(EVENT_NAME, EVENT_NAME_OUT),
        'opdata': regsub(field(8), '\\1'),
        'priority': priority,
        'type': 'MULTIPLE',
        'manual_close': 'YES',
        'description': f'UEM severity {sev} ({name}). One problem per alarm instance '
                       f'(nbiEntityId). Closed by the UEM Clear event for the same entity '
                       f'(trigger tag correlation on nbi.entity), or manually. Repeats are '
                       f'dropped by the global correlation rule described in the template '
                       f'description.',
        'tags': problem_tags(),
    })

triggers.append({
    'uuid': uid('trigger:Astro25 NBI promoted event'),
    'expression': f'find(/{TEMPLATE}/{PROMOTED_KEY},,"regexp","^[1-5][|]")=1',
    'recovery_mode': 'RECOVERY_EXPRESSION',
    'recovery_expression': f'nodata(/{TEMPLATE}/{PROMOTED_KEY},{{$ASTRO.NBI.PROMOTED.TTL}})=1',
    'name': 'Astro25 NBI promoted event',
    'event_name': regsub(EVENT_NAME, EVENT_NAME_OUT),
    'opdata': regsub(field(8), '\\1'),
    'priority': 'HIGH',
    'type': 'MULTIPLE',
    'manual_close': 'YES',
    'description': 'Informational UEM events promoted to alarms by {$ASTRO.NBI.PROMOTE.EVENTID} '
                   '(default: "Unable to get Zone Information"). The UEM sends no Clear for '
                   'these, so every open promoted problem closes once the stream has been '
                   'silent for {$ASTRO.NBI.PROMOTED.TTL}, or manually. Repeats are dropped by '
                   'the same global correlation rule as the alarm triggers.',
    'tags': problem_tags(),
})

export = {
    'zabbix_export': {
        'version': '7.4',
        'template_groups': [{'uuid': uid('group:Templates/Astro25'), 'name': 'Templates/Astro25'}],
        'templates': [{
            'uuid': uid('template:' + TEMPLATE),
            'template': TEMPLATE,
            'name': TEMPLATE,
            'description': DESCRIPTION,
            'groups': [{'name': 'Templates/Astro25'}],
            'items': items,
            'macros': [{'macro': m, 'value': v, 'description': d} for m, v, d in MACROS],
        }],
        'triggers': triggers,
    }
}


class Dumper(yaml.SafeDumper):
    pass


def str_presenter(dumper, data):
    style = '|' if '\n' in data else None
    return dumper.represent_scalar('tag:yaml.org,2002:str', data, style=style)


Dumper.add_representer(str, str_presenter)

# Importable template lives beside the source directory, following the repo's
# Vendor/template_vendor_thing.yaml convention.
out = HERE.parent / 'template_motorola_astro25_uem_nbi_alarms.yaml'
text = yaml.dump(export, Dumper=Dumper, sort_keys=False, allow_unicode=True, width=1000)
out.write_text(text, encoding='utf-8')
UUIDS_FILE.write_text(json.dumps(_uuids, indent=1, sort_keys=True) + '\n', encoding='utf-8')
(HERE / 'macros.json').write_text(json.dumps({m: v for m, v, _ in MACROS}, indent=1), encoding='utf-8')

# --- validation -----------------------------------------------------------
loaded = yaml.safe_load(text)
tpl = loaded['zabbix_export']['templates'][0]
keys = {i['key'] for i in tpl['items']}
macro_names = {m['macro'] for m in tpl['macros']}
for t in loaded['zabbix_export']['triggers']:
    for expr in (t['expression'], t['recovery_expression']):
        for ref in re.findall(r'/([^/]+)/([^,)]+)', expr):
            assert ref[0] == TEMPLATE, ref
            assert ref[1] in keys, f'trigger references unknown key {ref[1]}'
        for m in re.findall(r'\{\$[A-Z0-9._]+\}', expr):
            assert m in macro_names, f'trigger references undefined macro {m}'
for i in tpl['items']:
    if 'master_item' in i:
        assert i['master_item']['key'] in keys
    for step in i.get('preprocessing', []):
        for m in re.findall(r'\{\$[A-Z0-9._]+\}', step['parameters'][0]):
            assert m in macro_names, f'script references undefined macro {m}'
for m, v, _ in MACROS:
    assert '/' not in v and "'" not in v, f'macro {m} default contains a forbidden character'
    # Macros used inside a JS string literal (not a regex literal) lose backslashes.
    if m in ('{$ASTRO.NBI.SEVERITY.OVERRIDE}', '{$ASTRO.NBI.SITE.ALIASES}'):
        assert '\\' not in v, f'macro {m} default must not contain backslashes'
ids = re.findall(r'uuid: ([0-9a-f]{32})', text)
assert len(ids) == len(set(ids)), 'duplicate uuid'
for h in ids:
    assert uuid.UUID(hex=h).version == 4, h
# Round-trip the embedded scripts unchanged.
by_key = {i['key']: i for i in tpl['items']}
assert by_key[ALARM_KEY]['preprocessing'][0]['parameters'][0] == js('alarm-stream.js')
assert by_key[PROMOTED_KEY]['preprocessing'][0]['parameters'][0] == js('promoted-stream.js')
assert by_key[FEED_KEY]['preprocessing'][0]['parameters'][0] == js('decoded-feed.js')
print(f'OK  {out.name}: {len(text.splitlines())} lines, {len(items)} items, '
      f'{len(triggers)} triggers, {len(MACROS)} macros, {len(ids)} uuids')
