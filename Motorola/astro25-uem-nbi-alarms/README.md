# Astro25 UEM NBI Alarms

Zabbix 7.4 template that turns the SNMPv3 trap stream from a Motorola ASTRO 25 Unified
Event Manager (UEM) NorthBound Interface into one Zabbix problem per UEM alarm instance,
closed by the UEM Clear, tagged for per-site and per-device alerting.

The importable template is `../template_motorola_astro25_uem_nbi_alarms.yaml`. It is
generated; edit the sources in this directory and rebuild.

## Sources

| File | Role |
|------|------|
| `build.py` | Assembles the template, generates UUIDv4 ids, validates YAML and trigger references, writes `macros.json` for the test harness |
| `site.js` | Shared site resolver, prepended to the two problem streams (alias macro, `z<zone><s|rf|nmd><site>` device naming, `siteNN` / `Site Link NN`, FQDN label, trailing `at <name>`) |
| `alarm-stream.js` | Alarm categories only (nbiEventType 2/4/11/13), suppress macros, roll-up junk filter |
| `promoted-stream.js` | Informational events promoted to alarms by `{$ASTRO.NBI.PROMOTE.EVENTID}` |
| `decoded-feed.js` | Every trap decoded, history only |
| `test.js` | Replays captured traps through the scripts with the default macro values |

## Build and test

```bash
python build.py
node test.js /path/to/traps.json
```

`traps.json` is a JSON array of raw `snmptrap.fallback` values captured from the proxy.
The fixtures used during development contain internal hostnames and addresses and are
kept outside this repository on purpose.

## How it works

Varbinds arrive under `.1.3.6.1.4.1.161.3.10.105.x` (NBI Developers Guide MN005131A01-A,
Table 5): `.4` nbiEventId (UEM Identifier), `.5` nbiEventType, `.6` nbiEntityId (failure
object, the alarm instance key), `.7` nbiEntityName, `.8` managed resource, `.9` severity,
`.13` text.

* One raw `SNMP_TRAP` item, three dependent JavaScript streams.
* Five per-severity triggers in Multiple mode with trigger-level tag correlation on
  `nbi.entity`; the recovery expression matches severity 6 (Clear) on the same item.
  Verified against the 7.4 server source that a tag-correlated trigger stays in problem
  state until every open problem is recovered, so per-severity triggers do not miss clears.
* One promoted-event trigger closed by `nodata({$ASTRO.NBI.PROMOTED.TTL})`, because the UEM
  never clears transient informational events.
* `{$ASTRO.NBI.SEVERITY.OVERRIDE}` re-grades alarms by message text before the trigger is
  chosen (default: Failsoft and Site Trunking become Disaster, Wide Trunking acts as a
  Clear). The `nbi.severity` tag always keeps the UEM's own severity.
* Problem names are `device|entityName|text` for machine consumers.
* Tags: `nbi.site`, `nbi.device`, `nbi.entity`, `nbi.eventid`, `nbi.category`, `nbi.severity`.

## After import

One global correlation rule is required and cannot ship in a template. Data collection,
Event correlation: condition "Event tag pair: old `nbi.entity` = new `nbi.entity`",
operation "Close new event". Repeated UEM reports of an open alarm are then closed silently
(the server flags them no-action) and the original problem keeps its start time.

Link the template to a host whose SNMP interface address is the UEM's trap source. The
snmptrapd side (SNMPv3 `createUser -e <UEM engine id> MotoNorth SHA ... AES ...`) is
documented on the proxy, not here.

## Severity mapping

| UEM | Zabbix |
|-----|--------|
| 1 CommFailure | Disaster |
| 2 Critical | Disaster |
| 3 Major | High |
| 4 Minor | Average |
| 5 Warning | Warning |
| 6 Clear | closes the matching problem |
