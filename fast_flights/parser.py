import json

from selectolax.lexbor import LexborHTMLParser

from .model import (
    Airline,
    Airport,
    Alliance,
    CarbonEmission,
    Flights,
    JsMetadata,
    SimpleDatetime,
    SingleFlight,
)


class MetaList(list[Flights]):
    """Searched flights list, with metadata attached."""

    metadata: JsMetadata


def parse(html: str) -> MetaList:
    parser = LexborHTMLParser(html)

    # find js
    script = parser.css_first(r"script.ds\:1")
    return parse_js(script.text())


# Data discovery by @kftang, huge shout out!
def parse_js(js: str):
    data = js.split("data:", 1)[1].rsplit(",", 1)[0]

    payload = json.loads(data)

    alliances = []
    airlines = []

    (alliances_data, airlines_data) = (
        payload[7][1][0],
        payload[7][1][1],
    )

    for code, name in alliances_data:
        alliances.append(Alliance(code=code, name=name))

    for code, name in airlines_data:
        airlines.append(Airline(code=code, name=name))

    meta = JsMetadata(alliances=alliances, airlines=airlines)

    flights = MetaList()

    # Google's response splits results into two tabs: payload[2][0] is the
    # "Best" list (e.g. cheap nonstop LCCs like ZIPAIR), payload[3][0] is the
    # "Other" list (connecting itineraries). Read both and dedup, otherwise
    # the cheapest nonstop on a route can be silently dropped.
    seen_keys = set()
    for src in (
        payload[2][0] if isinstance(payload[2], list) and payload[2] else None,
        payload[3][0] if isinstance(payload[3], list) and payload[3] else None,
    ):
        if src is None:
            continue
        for k in src:
            f = _build_flight(k)
            key = (f.price, tuple((s.airline_code, s.flight_number) for s in f.flights))
            if key in seen_keys:
                continue
            seen_keys.add(key)
            flights.append(f)

    flights.metadata = meta
    return flights


def _build_flight(k) -> Flights:
    flight = k[0]
    price = k[1][0][1]

    typ = flight[0]
    airlines = flight[1]

    sg_flights = []

    # multiple flights!
    for single_flight in flight[2]:
        from_airport = Airport(code=single_flight[3], name=single_flight[4])
        to_airport = Airport(code=single_flight[6], name=single_flight[5])
        departure_time = single_flight[8]
        departure_date = single_flight[20]
        departure = SimpleDatetime(date=departure_date, time=departure_time)

        arrival_time = single_flight[10]
        arrival_date = single_flight[21]
        arrival = SimpleDatetime(date=arrival_date, time=arrival_time)

        plane_type = single_flight[17]

        duration = single_flight[11]

        # Per-segment carrier identity lives at single_flight[22][0:2]
        # (IATA airline code, flight number). Required for building the
        # step-2 ReturnFlightQuery tfs in scripts/_tfs_encoder.py.
        seg_extras = single_flight[22] if len(single_flight) > 22 else None
        airline_code = seg_extras[0] if seg_extras and len(seg_extras) > 0 else None
        flight_number = seg_extras[1] if seg_extras and len(seg_extras) > 1 else None

        sg_flights.append(
            SingleFlight(
                from_airport=from_airport,
                to_airport=to_airport,
                departure=departure,
                arrival=arrival,
                duration=duration,
                plane_type=plane_type,
                airline_code=airline_code,
                flight_number=flight_number,
            )
        )

    extras = flight[22]
    carbon_emission = extras[7]
    typical_carbon_emission = extras[8]

    return Flights(
        type=typ,
        price=price,
        airlines=airlines,
        flights=sg_flights,
        carbon=CarbonEmission(
            typical_on_route=typical_carbon_emission, emission=carbon_emission
        ),
    )
