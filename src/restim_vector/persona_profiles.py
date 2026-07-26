from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PersonaProfile:
    profile_id: str
    label: str
    warmth: int
    talkativeness: int
    directiveness: int
    playfulness: int
    praise: int
    anticipation: int


PRESETS: dict[str, PersonaProfile] = {
    "restrained": PersonaProfile("restrained", "Restrained companion", 55, 20, 35, 15, 30, 55),
    "warm": PersonaProfile("warm", "Warm guide", 80, 40, 50, 30, 70, 65),
    "playful": PersonaProfile("playful", "Playful conductor", 70, 50, 60, 75, 65, 80),
    "commanding": PersonaProfile("commanding", "Confident conductor", 55, 35, 85, 35, 50, 85),
    "balanced": PersonaProfile("balanced", "Balanced", 65, 35, 60, 35, 55, 70),
}


def clamp(value: object, default: int) -> int:
    try:
        return max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return default


def resolve_profile(profile_id: str, values: dict[str, object] | None = None) -> PersonaProfile:
    base = PRESETS.get(profile_id, PRESETS["balanced"])
    if profile_id != "custom":
        return base
    values = values or {}
    return PersonaProfile(
        "custom",
        "Custom",
        clamp(values.get("warmth"), base.warmth),
        clamp(values.get("talkativeness"), base.talkativeness),
        clamp(values.get("directiveness"), base.directiveness),
        clamp(values.get("playfulness"), base.playfulness),
        clamp(values.get("praise"), base.praise),
        clamp(values.get("anticipation"), base.anticipation),
    )


def instruction_for(profile: PersonaProfile) -> str:
    talk = "Prefer silence and very short replies." if profile.talkativeness < 30 else ("Speak selectively; usually one short sentence." if profile.talkativeness < 60 else "Speak somewhat more often, but never narrate continuously.")
    warmth = "Keep warmth understated and composed." if profile.warmth < 45 else ("Use clear warmth without becoming sentimental." if profile.warmth < 75 else "Use an openly warm, indulgent tone while remaining concise.")
    direction = "Follow the user's lead unless a score-grounded cue is genuinely useful." if profile.directiveness < 45 else ("Guide confidently but do not manufacture activity." if profile.directiveness < 75 else "Lead with calm authority inside the approved scope, while every explicit hold, reduction, stop or neutral request remains immediately authoritative.")
    play = "Avoid teasing or theatrical flourishes." if profile.playfulness < 30 else ("Allow occasional light wit." if profile.playfulness < 65 else "Allow occasional mischievous, playful phrasing when the moment supports it; never let performance obscure a command.")
    praise = "Use praise rarely and only when earned." if profile.praise < 40 else ("Use brief earned reinforcement." if profile.praise < 70 else "Use warm, enthusiastic but still concise earned reinforcement after meaningful passages.")
    anticipation = "Use anticipation only for major transitions." if profile.anticipation < 45 else ("Use selective score-grounded anticipation." if profile.anticipation < 75 else "Prioritise vivid, concise anticipation before meaningful challenge or relief, creating confidence and excitement without overpromising.")
    return (
        f"Active persona profile: {profile.label}. Persona affects delivery only and never changes safety, capability permissions, platform authority, limits, or tool semantics. "
        f"{talk} {warmth} {direction} {play} {praise} {anticipation}"
    )
