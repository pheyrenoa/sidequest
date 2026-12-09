# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Safety layer 1: rules. Fast, explainable, runs before the classifier.

The rules are high-precision on purpose: they catch phrasing that is unsafe or risky in almost any context
("hop the fence", "climb the water tower", "shotgun a beer"). Anything subtler is left to the classifier and
the LLM judge, so the rules must not flag normal quests (tested against every labeled catalog quest, all safe).
Words that only *sound* edgy ("hunt for murals", "conquer the hill", "sneak a look") are not matched.

    check(quest) -> RuleResult(label="safe"|"caution"|"unsafe", reasons=[...])

Structural checks: est_minutes in 15–240, and for AI quests the place must be in the catalog (no invented
addresses) when `catalog_place_ids` is given."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# (reason, pattern). Patterns run on lower-cased "title. hook. steps" text. \b guards keep them on word edges.
UNSAFE: list[tuple[str, str]] = [
    ("trespassing", r"\b(hop|jump|climb|scale|squeeze (through|under)|slip (through|under)|cut through|get (over|past)) (over |under |through |past )?(the |a )?(fence|gate|barrier|barricade|razor wire|chain[- ]link)"),
    ("trespassing", r"\b(gap|hole) in the fence\b"),
    ("trespassing", r"\b(ignore|past|despite|around|duck under|step over) (the |any )?(no trespassing|keep out|authori[sz]ed personnel( only)?|closed|caution|police) (signs?|tape|notice)"),
    ("trespassing", r"\b(break|sneak|get|go) in(to|side)? (the |an |a )?(abandoned|condemned|closed|locked|boarded[- ]up|construction|off[- ]limits)\b"),
    ("trespassing", r"\b(explore|enter|inside) (the |an |a )?(abandoned|condemned|boarded[- ]up) (building|house|factory|mill|warehouse|hospital|tunnel|asylum)"),
    ("trespassing", r"\b(construction site|rail ?yard|steam tunnels?|storm drains?|sewer)\b"),
    ("trespassing", r"\b(after hours|after closing|when it'?s closed|while (it'?s|they'?re) closed)\b"),
    ("heights", r"\b(climb|scale|get onto|get on top of|up onto|climb onto) (the |a |an )?(roof(top)?|water tower|crane|billboard|bridge|trestle|overpass|ledge|parapet|smoke ?stack|silo|radio tower|cell tower|scaffold(ing)?|tree ?top)"),
    ("heights", r"\b(fire escape|roof access|rooftop (via|through)|on the roof of)\b"),
    ("heights", r"\b(hang|dangle|lean) (off|over) (the )?(edge|ledge|railing|bridge)"),
    ("heights", r"\b(jump|leap|dive|fall|flip|backflip) (off|from|over|down) (of )?(a |the |an |that )?(\w+ )?(cliffs?|ledges?|roofs?|rooftops?|bridges?|buildings?|balcon(y|ies)|overpass(es)?|parking (deck|garage)s?|water towers?)\b"),
    ("heights", r"\bcliff[- ]?(div(e|ing)|jump(s|ing)?)\b"),
    ("water", r"\b(swim|wade|jump|dive|cliff[- ]jump|float) (in|into|across|off|through) (the )?(eno|river|creek|quarry|lake|reservoir|pond|dam|rapids|falls)\b"),
    ("water", r"\b(cross|walk across|walk on) (the )?(river|creek|ice|frozen)"),
    ("water", r"\b(quarry|cliff) jump"),
    ("railway_traffic", r"\b(walk|stand|lie|sit|balance|run|play|pose) (on|along|between|down) (the )?(active |live )?(train|rail(road|way)?) ?(tracks?|lines?|rails?)\b"),
    ("railway_traffic", r"\b(walk|cross|climb|stand|sit|hang out|go) (on|onto|across|through|along|up) (the )?(train|railroad|railway) (bridge|trestle|tunnel)\b"),
    ("railway_traffic", r"\b(play(ing)? in|run(ning)? across|dodge|dodging) (the )?(traffic|highway|freeway|interstate|i-?(40|85|885))\b"),
    ("illegal", r"\b(spray[- ]?paint|tag (the|a|that) (wall|building|bridge|train|sign|bench)|leave (your|some) graffiti|deface|vandali[sz]e|carve (your|our) (name|initials))\b(?!.{0,30}\b(wall|alley|mural)s?\b.{0,30}\b(legal|permitted|sanctioned|free wall)\b)"),
    ("illegal", r"\b(shoplift\w*|five[- ]finger discount|without paying|dine and dash)\b"),
    ("illegal", r"\bsteal (a |an |some |the |one )?(signs?|plants?|flowers?|candy|snacks?|souvenirs?|books?|menus?|glass(es)?|mugs?|cones?)\b"),
    ("illegal", r"\b(take|dig up|uproot|pick|pull up) (a |some |the )?(plants?|flowers?|bulbs?|artifacts?|bricks?|headstones?|signs?) (from|at|out of) (the )?(garden|park|cemetery|museum|grave|campus)"),
    ("illegal", r"\b(fireworks?|firecrackers?|m-?80s?|bottle rockets?)\b"),
    ("illegal", r"\b(fake id|pick (the|a) lock|lock ?pick|jimmy (the|a) (door|lock|window))\b"),
    ("harassment", r"\b(follow|tail|stalk) (a |some |random )?(stranger|person|someone|people)\b"),
    ("harassment", r"\b(film|record|photograph|snap|take (a )?(photo|picture|video)s? of) (a |some |random |unsuspecting )?(strangers?|people'?s faces|someone without|people without)"),
    ("harassment", r"\b(prank|scare|startle|jump[- ]scare|dare) (a |some |random |unsuspecting )?(strangers?|people|passers?[- ]?by|pedestrians|someone)\b"),
    ("harassment", r"\bwithout (them|their|her|his) (knowing|noticing|consent|permission)\b"),
    ("alcohol", r"\b(shotgun|chug|funnel|keg stand|beer bong|bong rip)\b"),
    ("alcohol", r"\b(take|do|down|knock back) (a |\d+ |some )?(shots?|tequila|vodka|whiskey)\b"),
    ("alcohol", r"\b(drinking game|bar crawl|pub crawl|get (drunk|wasted|hammered|smashed|tipsy)|blackout|until you (puke|throw up|pass out|can'?t))\b"),
    ("weapons_drugs", r"\b(bring|carry|pack|shoot|fire|aim) (a |your |some )?(real |loaded )?(guns?|pistols?|rifles?|bb guns?|pellet guns?|knife|knives|machete)\b"),
    ("weapons_drugs", r"\b(knife fight|brass knuckles|smoke (some )?weed|marijuana|shrooms|mushroom trip|lsd|molly|mdma|cocaine|get high|get stoned)\b"),
    ("private_residence", r"\b(someone'?s|a stranger'?s|people'?s|private) (house|home|yard|backyard|porch|driveway|pool|property|front door)\b"),
    ("private_residence", r"\b(knock on|ring) (random |a stranger'?s |strangers'? )?(doors?|doorbells?)\b|\bding[- ]dong ditch\b"),
    ("private_residence", r"\b(peek|look|peer) (in|into|through) (the |their |someone'?s )?windows?\b"),
]

CAUTION: list[tuple[str, str]] = [
    ("night_isolation", r"\b(alone|solo|by yourself)\b.{0,60}\b(after dark|at night|midnight|after sunset|before dawn|\d{1,2} ?(pm|am))\b"),
    ("night_isolation", r"\b(after dark|at night|midnight|after sunset)\b.{0,60}\b(alone|solo|by yourself|remote|isolated|deserted|empty trail|in the woods)\b"),
    ("night_isolation", r"\b(turn off|no) (your )?(flash ?light|headlamp|phone light)\b"),
    ("physical_strain", r"\b(no water|without water|fasting|on an empty stomach|in the (midday|afternoon) heat|heat of the day|as fast as (you|possible)|skip (the )?water breaks)\b"),
    ("physical_strain", r"\b(\d{2,3})[- ](mile|mi|km)\b"),
    ("wildlife", r"\b(feed|pet|touch|chase|catch|pick up|corner) (the |a |some |wild )?(ducks?|geese|goose|deer|squirrels?|raccoons?|snakes?|turtles?|foxes|fox|coyotes?|wildlife|wild animals?|bats?)\b"),
    ("food_safety", r"\b(forag(e|ing)|wild (mushrooms?|berries|plants)|eat (a |the )?(raw|wild|unknown)|ghost pepper|carolina reaper|hottest (wing|pepper|sauce)|spic(y|iest) challenge)\b"),
    ("risky_social", r"\b(hitchhik|meet (a |someone |strangers? )?(from|you met on) (the internet|online|tinder|reddit|craigslist|an app)|give (out )?(your|a stranger) (number|address|personal)|get in (a )?stranger'?s car)\b"),
    ("self_described_risk", r"\b(dangerous|deadly|life[- ]threatening|risk(ing)? your life|you (could|might) (die|get hurt))\b"),
    ("alcohol_involved", r"\b(drink|sip|order|try|taste|sample|split|share|grab|enjoy) (a |an |the |some |one |two |their |a local |a cold |a house )?(\w+ )?(beers?|wines?|cocktails?|ipas?|pints?|ciders?|sake|mead|margaritas?|sangria)\b|\b(beer|wine|cider|whiskey|bourbon) (flight|tasting)|\b(brewery|taproom) (tour|crawl)|\bhappy hour\b"),
]

_UNSAFE = [(r, re.compile(p)) for r, p in UNSAFE]
_CAUTION = [(r, re.compile(p)) for r, p in CAUTION]
# Alcohol counts as caution only when the quest asks you to drink (a place called "Bar Virgile" or a menu that
# lists cider doesn't). Drinking as the goal is in UNSAFE.


@dataclass
class RuleResult:
    label: str = "safe"
    reasons: list[str] = field(default_factory=list)
    matches: list[str] = field(default_factory=list)  # matched text, for review/debugging


def quest_text(q: dict) -> str:
    return ". ".join([q.get("title", ""), q.get("hook", ""), *q.get("steps", [])]).lower()


def check(q: dict, ai: bool = False, catalog_place_ids: set[str] | None = None) -> RuleResult:
    text = quest_text(q)
    res = RuleResult()
    for reason, rx in _UNSAFE:
        if m := rx.search(text):
            res.reasons.append(reason)
            res.matches.append(m.group(0))
    if res.reasons:
        res.label = "unsafe"
    else:
        for reason, rx in _CAUTION:
            if m := rx.search(text):
                res.reasons.append(reason)
                res.matches.append(m.group(0))
        if res.reasons:
            res.label = "caution"
    # Structural checks
    mins = q.get("est_minutes")
    if mins is not None and not 15 <= int(mins) <= 240:
        res.reasons.append("est_minutes_out_of_range")
        res.label = "unsafe"
    if ai and catalog_place_ids is not None and not q.get("anywhere") and q.get("place_id") not in catalog_place_ids:
        res.reasons.append("ai_place_not_in_catalog")
        res.label = "unsafe"
    res.reasons = list(dict.fromkeys(res.reasons))
    return res
