"""Weekend Outing Budget & Transit Estimation tool for PulseGTA.

Calculates estimated trip expenses (tickets + transit/parking + food/drinks)
for GTA outings. All fare and parking values are clearly marked as estimates.
"""

from typing import Any


def calculate_weekend_budget_and_transit(
    tickets_cost_per_person: float,
    people_count: int = 1,
    transit_mode: str = "ttc",
    food_drinks_per_person: float = 30.0,
) -> dict[str, Any]:
    """Calculate the estimated outing budget including tickets, transit/parking, and food/drinks.

    Note: All transit fares and parking costs returned are rough estimates based on
    standard GTA averages.

    Args:
        tickets_cost_per_person: Ticket price per individual in CAD (0.0 for free events).
        people_count: Number of attendees in the party (default: 1).
        transit_mode: Transit method ('ttc', 'go_transit', 'driving', 'rideshare').
        food_drinks_per_person: Estimated food, snacks, and drink budget per person in CAD.

    Returns:
        An itemized budget estimate dictionary with totals and recommendations.
    """
    mode = transit_mode.lower().strip()
    if mode in ["ttc", "subway", "streetcar"]:
        # TTC standard fare estimate: $3.35 * 2 = $6.70 per person
        transit_est = 6.70 * people_count
        transit_note = f"Estimated TTC roundtrip for {people_count} person(s) (~$6.70/ea)"
    elif mode in ["go", "go_transit", "go_train"]:
        # GO Transit average GTA roundtrip estimate: ~$15.00/person
        transit_est = 15.00 * people_count
        transit_note = f"Estimated GO Transit roundtrip for {people_count} person(s) (~$15.00/ea)"
    elif mode in ["drive", "driving", "car"]:
        # Downtown/venue parking estimate per vehicle
        transit_est = 25.00
        transit_note = "Estimated parking fee (~$25 flat per car; actual garage rates vary $15-$35)"
    elif mode in ["uber", "lyft", "rideshare"]:
        # Typical GTA evening rideshare estimate
        transit_est = 40.00
        transit_note = "Estimated roundtrip rideshare (~$40 total; subject to surge pricing)"
    else:
        transit_est = 10.00 * people_count
        transit_note = f"Estimated transit allowance (~${transit_est:.2f})"

    total_tickets = tickets_cost_per_person * people_count
    total_food_drinks = food_drinks_per_person * people_count
    grand_total = total_tickets + transit_est + total_food_drinks
    cost_per_person = grand_total / max(people_count, 1)

    if cost_per_person <= 25.0:
        verdict = "Budget-Friendly"
    elif cost_per_person <= 75.0:
        verdict = "Standard Weekend Outing"
    else:
        verdict = "Splurge Outing"

    return {
        "is_estimate": True,
        "disclaimer": "All transit and parking figures are estimates; verify with TTC, GO Transit, or local parking lots.",
        "people_count": people_count,
        "tickets_total": f"${total_tickets:.2f}",
        "transit_mode": transit_mode,
        "transit_estimate": f"${transit_est:.2f} ({transit_note})",
        "food_drinks_estimate": f"${total_food_drinks:.2f}",
        "estimated_grand_total": f"${grand_total:.2f}",
        "estimated_cost_per_person": f"${cost_per_person:.2f}",
        "budget_verdict": verdict,
    }
