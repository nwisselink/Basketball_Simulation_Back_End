"""Program tiers: power, high_major, mid_major, low_major.

Tiers come from the conference (sim_settings.json -> program_tiers). They give bigger
programs an edge in roster talent, recruiting, prestige and non-conference scheduling.
"""

TIERS = ["power", "high_major", "mid_major", "low_major"]


def _cfg(settings):
    return (settings or {}).get("program_tiers") or {}


def conference_tier(conf_id, settings):
    cfg = _cfg(settings)
    for tier, confs in cfg.get("conferences", {}).items():
        if conf_id in confs:
            return tier
    return cfg.get("default", "mid_major")


def team_tiers(membership, settings):
    """{team id: tier} for a season's conference membership."""
    return {t: conference_tier(c, settings) for c, members in membership.items() for t in members}


def tier_value(settings, key, tier, default=0.0):
    """A per-tier number from program_tiers[key], e.g. roster_talent_bonus."""
    return _cfg(settings).get(key, {}).get(tier, default)


def tier_rank(tier):
    """0 = power ... 3 = low_major (unknown tiers sort with mid majors)."""
    return TIERS.index(tier) if tier in TIERS else 2
