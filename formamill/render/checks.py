"""What a finished picture must meet. Plain numbers, shared by the worker and the assistant service."""


def passes(facts):
    """The checks a finished picture must meet. Taste is not one of them."""
    return (facts["burnt"] < .12 and facts["black"] < .15 and facts["product"] > .08
            and not facts["through_cabinets"] and not facts["blocked_doors"] and not facts["camera_inside"])


def score(facts):
    """Higher is safer. Used to order drafts, never to approve one."""
    return (3 * passes(facts) - 4 * facts["burnt"] - 3 * facts["black"] - abs(facts["product"] - .38)
            - 1.5 * abs(facts["brightness"] - .47) - 2 * max(0, .15 - facts["contrast"]))
