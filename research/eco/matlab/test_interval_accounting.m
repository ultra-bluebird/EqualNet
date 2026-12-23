function test_interval_accounting()
%TEST_INTERVAL_ACCOUNTING Self-checking tests for Interval. Run from the folder that holds Interval.m.
%   Corner tests, outward-rounding checks, rejection and contraction, the dependency problem, and an exact
%   rational enclosure test when the Symbolic Math Toolbox is licensed. Tier A (assumed).
%   SPDX-License-Identifier: MIT OR Apache-2.0
    rng(11);
    testOuterRounding();
    testSinglePointEnclosure();
    testRejectionAndContraction();
    testCornerHullMonotone();
    testCornerHullFailsWhenNotMonotone();
    testSharedVariableCancellation();
    testNaturalExtensionIsWiderThanCornersForRepeatedVariables();
    testScenarioHull();
    testDisplayRounding();
    testExactRationalWhenAvailable();
    fprintf('All Interval tests passed.\n');
end

function testOuterRounding()
    z = Interval(0.1) + Interval(0.2);
    assert(z.lo < z.hi);
    assert(contains(z, 0.1 + 0.2));
    d = Interval(1) / Interval(3);
    assert(d.lo < 1 / 3 && 1 / 3 < d.hi);
    assert(contains(Interval.fromDecimal(0.1), 0.1));
    threw = false;
    try
        Interval(1) / Interval(-1, 1);
    catch
        threw = true;
    end
    assert(threw);
    threw = false;
    try
        Interval(2, 1);
    catch
        threw = true;
    end
    assert(threw);
end

function testSinglePointEnclosure()
    % A correctly rounded single operation at any interior point lies inside the enclosure.
    for t = 1:2000
        a = sort(randn(1, 2) * 100);
        b = sort(rand(1, 2) * 100 + 1);
        x = min(max(a(1) + rand * (a(2) - a(1)), a(1)), a(2));
        y = min(max(b(1) + rand * (b(2) - b(1)), b(1)), b(2));
        A = Interval(a(1), a(2));
        B = Interval(b(1), b(2));
        assert(contains(A + B, x + y));
        assert(contains(A - B, x - y));
        assert(contains(A * B, x * y));
        assert(contains(A / B, x / y));
    end
end

function testRejectionAndContraction()
    [Rc, Lc, s] = Interval.contractReservedLifetime(Interval(100, 120), Interval(50, 90));
    assert(isempty(Rc) && isempty(Lc) && strcmp(s, 'rejected_reserved_exceeds_lifetime'));
    [Rc, Lc, s] = Interval.contractReservedLifetime(Interval(10, 20), Interval(50, 90));
    assert(strcmp(s, 'feasible_everywhere') && Rc.hi == 20 && Lc.lo == 50);
    [Rc, Lc, s] = Interval.contractReservedLifetime(Interval(40, 100), Interval(50, 90));
    assert(strcmp(s, 'contracted_partially_infeasible') && Rc.lo == 40 && Rc.hi == 90 && Lc.lo == 50 && Lc.hi == 90);
    [~, ~, s] = Interval.contractReservedLifetime(Interval(50, 50), Interval(50, 60));
    assert(strcmp(s, 'feasible_everywhere'));
    for t = 1:5000
        r = sort(rand(1, 2) * 100);
        l = sort(rand(1, 2) * 100);
        R = Interval(r(1), r(2));
        L = Interval(l(1), l(2));
        [Rc, Lc, s] = Interval.contractReservedLifetime(R, L);
        for k = 1:5
            rp = r(1) + rand * (r(2) - r(1));
            lp = l(1) + rand * (l(2) - l(1));
            rp = min(max(rp, r(1)), r(2));
            lp = min(max(lp, l(1)), l(2));
            if rp <= lp
                assert(~isempty(Rc) && contains(Rc, rp) && contains(Lc, lp), s);
            end
        end
    end
    [rem, s] = Interval.remainingHours(Interval(40, 100), Interval(50, 90));
    assert(strcmp(s, 'contracted_partially_infeasible') && rem.lo >= 0);
    threw = false;
    try
        Interval.contractReservedLifetime(Interval(-1, 5), Interval(0, 10));
    catch
        threw = true;
    end
    assert(threw);
end

function testCornerHullMonotone()
    f = @(c) c{2} - c{1};
    H = Interval.cornerHull(f, [10 50], [40 90]);
    assert(abs(H.lo - (50 - 40)) < 1e-12 && abs(H.hi - (90 - 10)) < 1e-12);
    assert(H.lo <= 10 && H.hi >= 80);
end

function testCornerHullFailsWhenNotMonotone()
    % (x - 0.5)^2 on [0, 1] is not monotone: both corners give 0.25, but the range is [0, 0.25].
    g = @(c) (c{1} - 0.5) * (c{1} - 0.5);
    Hc = Interval.cornerHull(g, 0, 1);
    assert(~contains(Hc, 0));
    nat = (Interval(0, 1) - 0.5) * (Interval(0, 1) - 0.5);
    assert(contains(nat, 0) && contains(nat, 0.25));
end

function testSharedVariableCancellation()
    h = @(c) (c{3} - c{1}) - (c{3} - c{2});
    H = Interval.cornerHull(h, [10 20 100], [15 30 200]);
    R1 = Interval(10, 15);
    R2 = Interval(20, 30);
    L = Interval(100, 200);
    nat = (L - R1) - (L - R2);
    assert(contains(H, 5) && contains(H, 20));
    assert(width(H) < width(nat) / 5);
    assert(isSubsetOf(H, nat));
end

function testNaturalExtensionIsWiderThanCornersForRepeatedVariables()
    R = Interval(40, 60);
    L = Interval(100, 120);
    nat = (L - R) / L;
    cor = Interval.cornerHull(@(c) (c{2} - c{1}) / c{2}, [40 100], [60 120]);
    assert(isSubsetOf(cor, nat));
    assert(width(cor) < width(nat));
    assert(contains(cor, 1 - 60 / 100) && contains(cor, 1 - 40 / 120));
end

function testScenarioHull()
    boxes = {struct('R', Interval(100, 120), 'L', Interval(50, 90)), ...
             struct('R', Interval(10, 20), 'L', Interval(50, 90)), ...
             struct('R', Interval(40, 100), 'L', Interval(50, 90))};
    H = Interval.scenarioHull(boxes);
    assert(H.kept == 2 && H.rejected == 1 && strcmp(H.status, 'ok'));
    assert(H.hull.lo <= 30 && H.hull.hi >= 80);
    allBad = Interval.scenarioHull({struct('R', Interval(100, 120), 'L', Interval(50, 90))});
    assert(strcmp(allBad.status, 'all_scenarios_rejected') && isempty(allBad.hull));
end

function testDisplayRounding()
    s = toDisplay(Interval(0.12345, 0.12355), 3);
    assert(strcmp(s.text, '[0.123, 0.124]'));
    p = toDisplay(Interval(0.1), 1);
    assert(p.lo <= 0.1 && p.hi >= 0.1);
    n = toDisplay(Interval(-0.12355, -0.12345), 3);
    assert(n.lo <= -0.12355 && n.hi >= -0.12345);
end

function testExactRationalWhenAvailable()
    if ~license('test', 'Symbolic_Toolbox')
        fprintf('Exact rational test skipped: Symbolic Math Toolbox not licensed.\n');
        return
    end
    for t = 1:200
        a = sort(rand(1, 2) * 100);
        b = sort(rand(1, 2) * 100 + 1);
        A = Interval(a(1), a(2));
        B = Interval(b(1), b(2));
        Z = (B - A) / B;
        x = min(max(a(1) + rand * (a(2) - a(1)), a(1)), a(2));
        y = min(max(b(1) + rand * (b(2) - b(1)), b(1)), b(2));
        xs = sym(x, 'f');
        ys = sym(y, 'f');
        v = (ys - xs) / ys;
        assert(sym(Z.lo, 'f') <= v && v <= sym(Z.hi, 'f'));
    end
end
