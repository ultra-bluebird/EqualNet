/-
  Karma requirement map as an ordinal map. Proposed; not compiled by the author.
  Relies on Mathlib's Order.embedding_from_countable_to_dense (name and arguments unverified).
  SPDX-License-Identifier: MIT OR Apache-2.0
-/
import Mathlib

namespace Pnex

/-- Requirement map: strictly increasing from tiers into the companion-held order. -/
def StrictRequirement {J : Type*} [Preorder J] (R : ℕ → J) : Prop := StrictMono R

/-- L1. A countable linear order of judgement states embeds in ℚ.
    A numeric reading exists, but it is never canonical. -/
theorem embeds_in_rationals (J : Type*) [LinearOrder J] [Countable J] :
    Nonempty (J ↪o ℚ) :=
  Order.embedding_from_countable_to_dense J ℚ

/-- L2. A strict requirement map composed with such an embedding is a strictly increasing rational sequence. -/
theorem numeric_reading_exists {J : Type*} [LinearOrder J] [Countable J]
    (R : ℕ → J) (hR : StrictRequirement R) :
    ∃ f : J ↪o ℚ, StrictMono ((f : J → ℚ) ∘ R) := by
  obtain ⟨f⟩ := embeds_in_rationals J
  exact ⟨f, f.strictMono.comp hR⟩

/-- L3. Any strictly increasing reparametrisation of a numeric reading is another valid reading,
    so only the order carries meaning, not differences or ratios. -/
theorem reading_not_canonical {J : Type*} [LinearOrder J] (f : J → ℚ) (h : ℚ → ℚ)
    (hf : StrictMono f) (hh : StrictMono h) : StrictMono (h ∘ f) :=
  hh.comp hf

/-- L4. A poset with two incomparable elements has no order embedding into a linear order,
    so a non-chain judgement space cannot be read as numbers without losing structure. -/
theorem no_numeric_reading_of_incomparable {P L : Type*} [PartialOrder P] [LinearOrder L]
    (a b : P) (hab : ¬ a ≤ b) (hba : ¬ b ≤ a) : IsEmpty (P ↪o L) := by
  refine ⟨fun f => ?_⟩
  rcases le_total (f a) (f b) with h | h
  · exact hab (f.le_iff_le.mp h)
  · exact hba (f.le_iff_le.mp h)

/-- Non-chain example: two incomparable judgement facets. -/
example : IsEmpty (Set Bool ↪o ℚ) :=
  no_numeric_reading_of_incomparable ({true} : Set Bool) {false}
    (fun h => by simpa using h (Set.mem_singleton true))
    (fun h => by simpa using h (Set.mem_singleton false))

end Pnex
