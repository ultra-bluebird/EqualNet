classdef Interval
    %INTERVAL Rectangular enclosure [lo, hi] with outward rounding on every bound.
    %   Every arithmetic result is widened by one eps() on each side. IEEE 754 round-to-nearest returns a
    %   result within half a unit in the last place of the exact value, so x in [r - eps(r), r + eps(r)]
    %   whenever r is the rounded value of the exact real x; the widening therefore keeps the enclosure
    %   property, at the cost of never returning exact bounds. Numeric operands are treated as exact doubles;
    %   use Interval.fromDecimal for decimal literals such as 0.1.
    %
    %   Joint scenarios: variables that appear more than once in an expression make natural interval
    %   arithmetic wider than the true range (the dependency problem). Interval.cornerHull evaluates an
    %   expression at all corners of a joint box and is exact ONLY when the expression is monotone in every
    %   variable on that box; the caller must know this. Tier A (assumed).
    %   SPDX-License-Identifier: MIT OR Apache-2.0

    properties (SetAccess = private)
        lo = 0
        hi = 0
    end

    methods
        function obj = Interval(lo, hi)
            if nargin == 0
                return
            end
            if nargin == 1
                hi = lo;
            end
            if ~(isnumeric(lo) && isnumeric(hi) && isscalar(lo) && isscalar(hi) && isreal(lo) && isreal(hi))
                error('Interval:type', 'Bounds must be real numeric scalars.');
            end
            lo = double(lo);
            hi = double(hi);
            if isnan(lo) || isnan(hi) || lo > hi
                error('Interval:order', 'Need lo <= hi and no NaN.');
            end
            obj.lo = lo;
            obj.hi = hi;
        end

        function r = plus(a, b)
            [a, b] = Interval.lift(a, b);
            r = Interval(Interval.down(a.lo + b.lo), Interval.up(a.hi + b.hi));
        end

        function r = minus(a, b)
            [a, b] = Interval.lift(a, b);
            r = Interval(Interval.down(a.lo - b.hi), Interval.up(a.hi - b.lo));
        end

        function r = uminus(a)
            r = Interval(-a.hi, -a.lo);
        end

        function r = times(a, b)
            [a, b] = Interval.lift(a, b);
            p = [a.lo * b.lo, a.lo * b.hi, a.hi * b.lo, a.hi * b.hi];
            if any(isnan(p))
                error('Interval:nan', 'Product is undefined (0 times Inf).');
            end
            r = Interval(Interval.down(min(p)), Interval.up(max(p)));
        end

        function r = mtimes(a, b)
            r = times(a, b);
        end

        function r = rdivide(a, b)
            [a, b] = Interval.lift(a, b);
            if b.lo <= 0 && b.hi >= 0
                error('Interval:divZero', 'Divisor interval contains zero.');
            end
            q = [a.lo / b.lo, a.lo / b.hi, a.hi / b.lo, a.hi / b.hi];
            if any(isnan(q))
                error('Interval:nan', 'Quotient is undefined (Inf over Inf).');
            end
            r = Interval(Interval.down(min(q)), Interval.up(max(q)));
        end

        function r = mrdivide(a, b)
            r = rdivide(a, b);
        end

        function tf = contains(a, x)
            tf = a.lo <= x && x <= a.hi;
        end

        function tf = isSubsetOf(a, b)
            tf = b.lo <= a.lo && a.hi <= b.hi;
        end

        function w = width(a)
            w = Interval.up(a.hi - a.lo);
        end

        function c = clipNonnegative(a)
            if a.hi < 0
                error('Interval:negative', 'Interval lies entirely below zero.');
            end
            c = Interval(max(a.lo, 0), a.hi);
        end

        function s = toDisplay(a, decimals)
            if ~(isscalar(decimals) && decimals >= 0 && decimals == floor(decimals) && decimals <= 15)
                error('Interval:decimals', 'decimals must be an integer from 0 to 15.');
            end
            scale = 10 ^ decimals;
            lo = floor(Interval.down(a.lo * scale)) / scale;
            hi = ceil(Interval.up(a.hi * scale)) / scale;
            fmt = sprintf('[%%.%df, %%.%df]', decimals, decimals);
            s = struct('lo', lo, 'hi', hi, 'text', sprintf(fmt, lo, hi));
        end
    end

    methods (Static)
        function [a, b] = lift(a, b)
            if ~isa(a, 'Interval')
                a = Interval(a);
            end
            if ~isa(b, 'Interval')
                b = Interval(b);
            end
        end

        function y = down(x)
            if isinf(x)
                y = x;
            else
                y = x - eps(x);
            end
        end

        function y = up(x)
            if isinf(x)
                y = x;
            else
                y = x + eps(x);
            end
        end

        function r = fromDecimal(x)
            r = Interval(Interval.down(x), Interval.up(x));
        end

        function H = hullOf(items)
            if isempty(items)
                error('Interval:empty', 'Need at least one interval.');
            end
            lo = items{1}.lo;
            hi = items{1}.hi;
            for i = 2:numel(items)
                lo = min(lo, items{i}.lo);
                hi = max(hi, items{i}.hi);
            end
            H = Interval(lo, hi);
        end

        function [Rc, Lc, status] = contractReservedLifetime(R, L)
            % Feasible set: reserved hours r in R, lifetime l in L, with r <= l. Every feasible point stays
            % inside the returned boxes. A case with R.lo > L.hi has no feasible point and is rejected.
            if R.lo < 0 || L.lo < 0
                error('Interval:negativeHours', 'Hours must be non-negative.');
            end
            if R.lo > L.hi
                Rc = [];
                Lc = [];
                status = 'rejected_reserved_exceeds_lifetime';
                return
            end
            if R.hi <= L.lo
                Rc = R;
                Lc = L;
                status = 'feasible_everywhere';
                return
            end
            Rc = Interval(R.lo, min(R.hi, L.hi));
            Lc = Interval(max(L.lo, R.lo), L.hi);
            status = 'contracted_partially_infeasible';
        end

        function [rem, status] = remainingHours(R, L)
            [Rc, Lc, status] = Interval.contractReservedLifetime(R, L);
            if isempty(Rc)
                rem = [];
                return
            end
            rem = clipNonnegative(Lc - Rc);
        end

        function H = cornerHull(f, lo, hi)
            % f takes a 1-by-n cell array of degenerate Interval objects and returns an Interval.
            n = numel(lo);
            if n ~= numel(hi) || n < 1 || n > 20
                error('Interval:corners', 'Need 1 to 20 coordinates with matching bounds.');
            end
            if any(lo > hi) || any(isnan(lo)) || any(isnan(hi))
                error('Interval:order', 'Need lo <= hi and no NaN.');
            end
            H = [];
            for k = 0:(2 ^ n - 1)
                c = cell(1, n);
                for j = 1:n
                    if bitget(k, j)
                        c{j} = Interval(hi(j));
                    else
                        c{j} = Interval(lo(j));
                    end
                end
                v = f(c);
                if isempty(H)
                    H = v;
                else
                    H = Interval.hullOf({H, v});
                end
            end
        end

        function H = scenarioHull(boxes)
            % boxes: cell array of structs with fields R and L (Interval). Rejected scenarios are dropped and
            % counted; the hull of the remaining remaining-hours enclosures encloses their union.
            kept = {};
            for i = 1:numel(boxes)
                rem = Interval.remainingHours(boxes{i}.R, boxes{i}.L);
                if ~isempty(rem)
                    kept{end + 1} = rem; %#ok<AGROW>
                end
            end
            if isempty(kept)
                H = struct('hull', [], 'kept', 0, 'rejected', numel(boxes), 'status', 'all_scenarios_rejected');
            else
                H = struct('hull', Interval.hullOf(kept), 'kept', numel(kept), 'rejected', numel(boxes) - numel(kept), 'status', 'ok');
            end
        end
    end
end
