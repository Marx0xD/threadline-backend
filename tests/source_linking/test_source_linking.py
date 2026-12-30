from types import SimpleNamespace
from typing import cast

from app.features.source_intelligence.models import (
    SourceFile,
    SourceRoute,
    SourceSnapshot,
    SourceSymbol,
)
from app.features.source_linking.source_resolver import (
    RuntimeSourceClues,
    SourceResolution,
    SourceResolver,
)

source_route = cast(
    SourceRoute,
    SimpleNamespace(
        method="GET",
        path="/users/{user_id}",
        handler="get_user",
    ),
)

source_file = cast(
    SourceFile,
    SimpleNamespace(
        relative_path="app/api/users.py",
        source_routes=[source_route],
        source_symbols=[],
    ),
)

snapshot = cast(
    SourceSnapshot,
    SimpleNamespace(
        source_files=[source_file],
    ),
)


def test_resolve_returns_matched_for_normalized_route_and_method():
    source_resolver = SourceResolver()
    clues = RuntimeSourceClues(
        http_method=" get ",
        http_route="users/{user_id}/",
    )

    result = source_resolver.resolve(snapshot=snapshot, clues=clues)
    assert result.status == "matched"
    assert len(result.candidates) == 1
    assert result.matched_file is source_file
    assert result.matched_route is source_route
    assert result.matched_symbol is None
    assert result.candidates[0].source_file is source_file
    assert result.candidates[0].source_route is source_route
    assert result.clues_used == ["http_route", "http_method"]


def make_route(
    *,
    method: str = "GET",
    path: str = "/orders",
    handler: str = "get_orders",
) -> SourceRoute:
    return cast(
        SourceRoute,
        SimpleNamespace(
            method=method,
            path=path,
            handler=handler,
        ),
    )


def make_symbol(
    *,
    name: str = "get_orders",
    qualified_name: str = "app.api.orders.get_orders",
) -> SourceSymbol:
    return cast(
        SourceSymbol,
        SimpleNamespace(
            name=name,
            qualified_name=qualified_name,
        ),
    )


def make_file(
    *,
    relative_path: str = "app/api/orders.py",
    routes: tuple[SourceRoute, ...] = (),
    symbols: tuple[SourceSymbol, ...] = (),
) -> SourceFile:
    return cast(
        SourceFile,
        SimpleNamespace(
            relative_path=relative_path,
            source_routes=list(routes),
            source_symbols=list(symbols),
        ),
    )


def make_snapshot(*source_files: SourceFile) -> SourceSnapshot:
    return cast(
        SourceSnapshot,
        SimpleNamespace(source_files=list(source_files)),
    )


def assert_empty_resolution(
    result: SourceResolution,
    *,
    status: str,
    clues_used: list[str],
) -> None:
    assert result.status == status
    assert isinstance(result.candidates, list)
    assert result.candidates == []
    assert result.matched_file is None
    assert result.matched_route is None
    assert result.matched_symbol is None
    assert result.clues_used == clues_used


def assert_matched_route(
    result: SourceResolution,
    *,
    expected_file: SourceFile,
    expected_route: SourceRoute,
    clues_used: list[str],
) -> None:
    assert result.status == "matched"
    assert isinstance(result.candidates, list)
    assert len(result.candidates) == 1
    assert result.matched_file is expected_file
    assert result.matched_route is expected_route
    assert result.matched_symbol is None
    assert result.candidates[0].source_file is expected_file
    assert result.candidates[0].source_route is expected_route
    assert result.candidates[0].source_symbol is None
    assert result.clues_used == clues_used


def assert_matched_symbol(
    result: SourceResolution,
    *,
    expected_file: SourceFile,
    expected_symbol: SourceSymbol,
    clues_used: list[str],
) -> None:
    assert result.status == "matched"
    assert isinstance(result.candidates, list)
    assert len(result.candidates) == 1
    assert result.matched_file is expected_file
    assert result.matched_route is None
    assert result.matched_symbol is expected_symbol
    assert result.candidates[0].source_file is expected_file
    assert result.candidates[0].source_route is None
    assert result.candidates[0].source_symbol is expected_symbol
    assert result.clues_used == clues_used


def assert_ambiguous_resolution(
    result: SourceResolution,
    *,
    candidate_count: int,
    clues_used: list[str],
) -> None:
    assert result.status == "ambiguous"
    assert isinstance(result.candidates, list)
    assert len(result.candidates) == candidate_count
    assert result.matched_file is None
    assert result.matched_route is None
    assert result.matched_symbol is None
    assert result.clues_used == clues_used


def test_resolve_returns_insufficient_runtime_clues_when_clues_are_empty() -> None:
    result = SourceResolver().resolve(
        snapshot=make_snapshot(),
        clues=RuntimeSourceClues(),
    )

    assert_empty_resolution(
        result,
        status="insufficient_runtime_clues",
        clues_used=[],
    )


def test_resolve_returns_insufficient_runtime_clues_when_only_method_exists() -> None:
    result = SourceResolver().resolve(
        snapshot=make_snapshot(),
        clues=RuntimeSourceClues(http_method="GET"),
    )

    assert_empty_resolution(
        result,
        status="insufficient_runtime_clues",
        clues_used=[],
    )


def test_resolve_returns_insufficient_runtime_clues_when_only_handler_exists() -> None:
    result = SourceResolver().resolve(
        snapshot=make_snapshot(),
        clues=RuntimeSourceClues(handler="get_orders"),
    )

    assert_empty_resolution(
        result,
        status="insufficient_runtime_clues",
        clues_used=[],
    )


def test_resolve_returns_insufficient_runtime_clues_when_only_file_path_exists() -> (
    None
):
    result = SourceResolver().resolve(
        snapshot=make_snapshot(),
        clues=RuntimeSourceClues(relative_file_path="app/api/orders.py"),
    )

    assert_empty_resolution(
        result,
        status="insufficient_runtime_clues",
        clues_used=[],
    )


def test_resolve_returns_insufficient_runtime_clues_when_initiators_are_blank() -> None:
    result = SourceResolver().resolve(
        snapshot=make_snapshot(),
        clues=RuntimeSourceClues(
            http_route=" \t ",
            symbol_name="  ",
            qualified_symbol_name="\n",
        ),
    )

    assert_empty_resolution(
        result,
        status="insufficient_runtime_clues",
        clues_used=[],
    )


def test_resolve_returns_matched_route_when_route_is_unique() -> None:
    route = make_route()
    source_file = make_file(routes=(route,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(http_route="/orders"),
    )

    assert_matched_route(
        result,
        expected_file=source_file,
        expected_route=route,
        clues_used=["http_route"],
    )


def test_resolve_returns_matched_route_when_runtime_route_uses_backslashes() -> None:
    route = make_route(path="/orders/{order_id}")
    source_file = make_file(routes=(route,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(http_route=r"orders\{order_id}\\"),
    )

    assert_matched_route(
        result,
        expected_file=source_file,
        expected_route=route,
        clues_used=["http_route"],
    )


def test_resolve_returns_no_match_when_route_method_is_wrong() -> None:
    route = make_route(method="POST")
    source_file = make_file(routes=(route,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(http_route="/orders", http_method="GET"),
    )

    assert_empty_resolution(
        result,
        status="no_match",
        clues_used=["http_route", "http_method"],
    )


def test_resolve_returns_ambiguous_when_route_has_duplicate_candidates() -> None:
    first_route = make_route()
    second_route = make_route(handler="list_orders")
    first_file = make_file(relative_path="app/api/orders.py", routes=(first_route,))
    second_file = make_file(
        relative_path="app/admin/orders.py",
        routes=(second_route,),
    )

    result = SourceResolver().resolve(
        snapshot=make_snapshot(first_file, second_file),
        clues=RuntimeSourceClues(http_route="/orders"),
    )

    assert_ambiguous_resolution(
        result,
        candidate_count=2,
        clues_used=["http_route"],
    )
    assert [candidate.source_route for candidate in result.candidates] == [
        first_route,
        second_route,
    ]


def test_resolve_returns_matched_route_when_method_distinguishes_duplicate_paths() -> (
    None
):
    get_route = make_route(method="GET")
    post_route = make_route(method="POST", handler="create_order")
    source_file = make_file(routes=(get_route, post_route))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(http_route="/orders", http_method=" post "),
    )

    assert_matched_route(
        result,
        expected_file=source_file,
        expected_route=post_route,
        clues_used=["http_route", "http_method"],
    )


def test_resolve_returns_matched_route_when_handler_narrows_candidates() -> None:
    first_route = make_route(handler="get_orders")
    second_route = make_route(handler="list_orders")
    source_file = make_file(routes=(first_route, second_route))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            http_route="/orders",
            handler=" list_orders ",
        ),
    )

    assert_matched_route(
        result,
        expected_file=source_file,
        expected_route=second_route,
        clues_used=["http_route", "handler"],
    )


def test_resolve_returns_matched_route_when_file_path_narrows_candidates() -> None:
    first_route = make_route()
    second_route = make_route()
    first_file = make_file(relative_path="app/api/orders.py", routes=(first_route,))
    second_file = make_file(
        relative_path="app/admin/orders.py",
        routes=(second_route,),
    )

    result = SourceResolver().resolve(
        snapshot=make_snapshot(first_file, second_file),
        clues=RuntimeSourceClues(
            http_route="/orders",
            relative_file_path="app/admin/orders.py",
        ),
    )

    assert_matched_route(
        result,
        expected_file=second_file,
        expected_route=second_route,
        clues_used=["http_route", "relative_file_path"],
    )


def test_resolve_returns_matched_route_when_runtime_file_path_uses_backslashes() -> (
    None
):
    first_route = make_route()
    second_route = make_route()
    first_file = make_file(relative_path="app/api/orders.py", routes=(first_route,))
    second_file = make_file(
        relative_path="app/admin/orders.py",
        routes=(second_route,),
    )

    result = SourceResolver().resolve(
        snapshot=make_snapshot(first_file, second_file),
        clues=RuntimeSourceClues(
            http_route="/orders",
            relative_file_path=r".\app\admin\orders.py",
        ),
    )

    assert_matched_route(
        result,
        expected_file=second_file,
        expected_route=second_route,
        clues_used=["http_route", "relative_file_path"],
    )


def test_resolve_returns_no_match_without_symbol_fallback_when_handler_narrows_all_routes() -> (
    None
):
    route = make_route(handler="get_orders")
    symbol = make_symbol(name="fallback")
    source_file = make_file(routes=(route,), symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            http_route="/orders",
            handler="missing_handler",
            symbol_name="fallback",
        ),
    )

    assert_empty_resolution(
        result,
        status="no_match",
        clues_used=["http_route", "handler"],
    )


def test_resolve_returns_no_match_without_symbol_fallback_when_path_narrows_all_routes() -> (
    None
):
    route = make_route()
    symbol = make_symbol(name="fallback")
    source_file = make_file(routes=(route,), symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            http_route="/orders",
            relative_file_path="app/api/missing.py",
            symbol_name="fallback",
        ),
    )

    assert_empty_resolution(
        result,
        status="no_match",
        clues_used=["http_route", "relative_file_path"],
    )


def test_resolve_returns_route_match_when_route_and_symbol_both_match() -> None:
    route = make_route()
    symbol = make_symbol(name="get_orders")
    source_file = make_file(routes=(route,), symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            http_route="/orders",
            symbol_name="get_orders",
            qualified_symbol_name="app.api.orders.get_orders",
        ),
    )

    assert_matched_route(
        result,
        expected_file=source_file,
        expected_route=route,
        clues_used=["http_route"],
    )


def test_resolve_returns_matched_symbol_when_ordinary_name_is_unique() -> None:
    symbol = make_symbol(name="get_orders")
    source_file = make_file(symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(symbol_name=" get_orders "),
    )

    assert_matched_symbol(
        result,
        expected_file=source_file,
        expected_symbol=symbol,
        clues_used=["symbol_name"],
    )


def test_resolve_returns_matched_symbol_when_qualified_name_is_unique() -> None:
    symbol = make_symbol(
        name="handler",
        qualified_name="app.api.orders.get_orders",
    )
    source_file = make_file(symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            qualified_symbol_name=" app.api.orders.get_orders ",
        ),
    )

    assert_matched_symbol(
        result,
        expected_file=source_file,
        expected_symbol=symbol,
        clues_used=["qualified_symbol_name"],
    )


def test_resolve_returns_qualified_symbol_match_when_both_symbol_clues_are_usable() -> (
    None
):
    qualified_symbol = make_symbol(
        name="qualified_handler",
        qualified_name="app.api.orders.qualified_handler",
    )
    ordinary_symbol = make_symbol(
        name="ordinary_handler",
        qualified_name="app.api.orders.ordinary_handler",
    )
    source_file = make_file(symbols=(qualified_symbol, ordinary_symbol))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            qualified_symbol_name="app.api.orders.qualified_handler",
            symbol_name="ordinary_handler",
        ),
    )

    assert_matched_symbol(
        result,
        expected_file=source_file,
        expected_symbol=qualified_symbol,
        clues_used=["qualified_symbol_name"],
    )


def test_resolve_returns_ordinary_symbol_match_when_qualified_name_is_blank() -> None:
    symbol = make_symbol(name="get_orders")
    source_file = make_file(symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            qualified_symbol_name=" \t ",
            symbol_name="get_orders",
        ),
    )

    assert_matched_symbol(
        result,
        expected_file=source_file,
        expected_symbol=symbol,
        clues_used=["symbol_name"],
    )


def test_resolve_returns_no_match_when_qualified_clue_matches_only_symbol_name() -> (
    None
):
    symbol = make_symbol(
        name="get_orders",
        qualified_name="app.api.orders.get_orders",
    )
    source_file = make_file(symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(qualified_symbol_name="get_orders"),
    )

    assert_empty_resolution(
        result,
        status="no_match",
        clues_used=["qualified_symbol_name"],
    )


def test_resolve_returns_no_match_when_ordinary_clue_matches_only_qualified_name() -> (
    None
):
    symbol = make_symbol(
        name="get_orders",
        qualified_name="app.api.orders.get_orders",
    )
    source_file = make_file(symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(symbol_name="app.api.orders.get_orders"),
    )

    assert_empty_resolution(
        result,
        status="no_match",
        clues_used=["symbol_name"],
    )


def test_resolve_returns_ambiguous_when_ordinary_symbol_name_is_duplicated() -> None:
    first_symbol = make_symbol(
        name="get_orders",
        qualified_name="app.api.orders.get_orders",
    )
    second_symbol = make_symbol(
        name="get_orders",
        qualified_name="app.admin.orders.get_orders",
    )
    first_file = make_file(
        relative_path="app/api/orders.py",
        symbols=(first_symbol,),
    )
    second_file = make_file(
        relative_path="app/admin/orders.py",
        symbols=(second_symbol,),
    )

    result = SourceResolver().resolve(
        snapshot=make_snapshot(first_file, second_file),
        clues=RuntimeSourceClues(symbol_name="get_orders"),
    )

    assert_ambiguous_resolution(
        result,
        candidate_count=2,
        clues_used=["symbol_name"],
    )
    assert [candidate.source_symbol for candidate in result.candidates] == [
        first_symbol,
        second_symbol,
    ]
    assert all(candidate.source_route is None for candidate in result.candidates)


def test_resolve_returns_matched_symbol_when_file_path_narrows_duplicates() -> None:
    first_symbol = make_symbol(name="get_orders")
    second_symbol = make_symbol(name="get_orders")
    first_file = make_file(
        relative_path="app/api/orders.py",
        symbols=(first_symbol,),
    )
    second_file = make_file(
        relative_path="app/admin/orders.py",
        symbols=(second_symbol,),
    )

    result = SourceResolver().resolve(
        snapshot=make_snapshot(first_file, second_file),
        clues=RuntimeSourceClues(
            symbol_name="get_orders",
            relative_file_path="app/admin/orders.py",
        ),
    )

    assert_matched_symbol(
        result,
        expected_file=second_file,
        expected_symbol=second_symbol,
        clues_used=["symbol_name", "relative_file_path"],
    )


def test_resolve_returns_matched_symbol_when_narrowing_path_uses_backslashes() -> None:
    first_symbol = make_symbol(name="get_orders")
    second_symbol = make_symbol(name="get_orders")
    first_file = make_file(
        relative_path="app/api/orders.py",
        symbols=(first_symbol,),
    )
    second_file = make_file(
        relative_path="app/admin/orders.py",
        symbols=(second_symbol,),
    )

    result = SourceResolver().resolve(
        snapshot=make_snapshot(first_file, second_file),
        clues=RuntimeSourceClues(
            symbol_name="get_orders",
            relative_file_path=r".\app\admin\orders.py",
        ),
    )

    assert_matched_symbol(
        result,
        expected_file=second_file,
        expected_symbol=second_symbol,
        clues_used=["symbol_name", "relative_file_path"],
    )


def test_resolve_returns_no_match_when_symbol_path_narrows_all_candidates() -> None:
    symbol = make_symbol(name="get_orders")
    source_file = make_file(
        relative_path="app/api/orders.py",
        symbols=(symbol,),
    )

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            symbol_name="get_orders",
            relative_file_path="app/api/missing.py",
        ),
    )

    assert_empty_resolution(
        result,
        status="no_match",
        clues_used=["symbol_name", "relative_file_path"],
    )


def test_resolve_returns_no_match_when_symbol_case_differs() -> None:
    symbol = make_symbol(name="GetOrders")
    source_file = make_file(symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(symbol_name="getorders"),
    )

    assert_empty_resolution(
        result,
        status="no_match",
        clues_used=["symbol_name"],
    )


def test_resolve_returns_symbol_match_when_route_has_no_candidates() -> None:
    symbol = make_symbol(name="get_orders")
    source_file = make_file(symbols=(symbol,))

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            http_route="/missing",
            symbol_name="get_orders",
        ),
    )

    assert_matched_symbol(
        result,
        expected_file=source_file,
        expected_symbol=symbol,
        clues_used=["symbol_name"],
    )


def test_resolve_returns_symbol_match_with_only_symbol_clues_when_route_fallback_occurs() -> (
    None
):
    symbol = make_symbol(name="get_orders")
    source_file = make_file(
        relative_path="app/api/orders.py",
        symbols=(symbol,),
    )

    result = SourceResolver().resolve(
        snapshot=make_snapshot(source_file),
        clues=RuntimeSourceClues(
            http_route="/missing",
            http_method="POST",
            handler="missing_handler",
            symbol_name="get_orders",
            relative_file_path=r".\app\api\orders.py",
        ),
    )

    assert_matched_symbol(
        result,
        expected_file=source_file,
        expected_symbol=symbol,
        clues_used=["symbol_name", "relative_file_path"],
    )


def test_resolve_returns_no_match_with_route_clues_when_route_is_unmatched_without_symbol() -> (
    None
):
    result = SourceResolver().resolve(
        snapshot=make_snapshot(),
        clues=RuntimeSourceClues(
            http_route="/missing",
            http_method="GET",
            handler="unused_handler",
            relative_file_path="app/api/missing.py",
        ),
    )

    assert_empty_resolution(
        result,
        status="no_match",
        clues_used=["http_route", "http_method"],
    )


def test_resolve_returns_no_match_with_symbol_clues_when_symbol_is_unmatched() -> None:
    result = SourceResolver().resolve(
        snapshot=make_snapshot(),
        clues=RuntimeSourceClues(symbol_name="missing_symbol"),
    )

    assert_empty_resolution(
        result,
        status="no_match",
        clues_used=["symbol_name"],
    )
