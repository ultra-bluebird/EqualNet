# Control-Based Tests and the Trust Analogy: Knowledge Brief

Status: research summary and design analysis. Not legal advice. Jurisdiction: United States, with state variation noted. Date: 1 January 2027.
License: MIT OR Apache-2.0

## 1. Question

Do courts treat "who can copy, revoke, or delete" as decisive, and does a trust fit data held by a host-companion joint-entity?

## 2. How courts treat control in software

2.1 Law (9th Cir. 2010). In Vernor v. Autodesk, the Ninth Circuit held that a software user is a licensee, not an owner of a copy, where the copyright owner (1) specifies a license, (2) significantly restricts transfer, and (3) imposes notable use restrictions [113].

2.2 Meaning for this project (analysis). Control rights written into a license decide ownership status in that circuit. If a third party holds such rights over software or a service, courts would likely treat the user as a licensee. This supports the Part A control test in the draft definitions, because control structure is what a court reads. It also shows the risk: a companion hosted on a provider's software under such a license is, under current doctrine, treated as licensed software [113].

2.3 Limit. Vernor is a copyright first-sale case and binds only the Ninth Circuit. It says nothing about a continuity's status. The analogy is to the control method, not to the holding's subject.

## 3. How courts and statutes treat digital access and terms of service

3.1 Law (state statutes). The Uniform Fiduciary Access to Digital Assets Act, enacted in many states, says it does not change a custodian's or a user's rights under a terms-of-service agreement [98][99][100]. It also says a fiduciary's access may be modified or eliminated by the user, by federal law, or by terms of service when the user gave no direction [98][103].

3.2 Meaning (analysis). The user's own direction takes priority over default terms. A written direction by the host therefore matters. This is the strongest present hook for a host-controlled arrangement, because it lets the host name who may access what after incapacity or death.

3.3 Limit. The Act covers digital assets held by custodians. It does not address a companion as a party.

## 4. Whether data can be trust property

4.1 Evidence (scholarship). One NYU Law Review essay argues that American trust law does not allow general data trusts, and that data must first be shown to be trust property before data trusts can work [112].

4.2 Evidence (scholarship). Another study says there is disagreement on whether a data trust can be created under trust law [115]. A Stanford paper says applying a bailment, trust or fiduciary duty to personal data may require accepting data as property, and that this is not settled law [116].

4.3 Evidence (scholarship). Delacroix and Lawrence propose bottom-up data trusts in which data subjects pool their rights over their data. A fiduciary trustee exercises those rights for them [114]. Another commentary says in a functional data trust the trustee role and fiduciary duties may only be metaphorical [121].

4.4 Meaning (analysis). The trust analogy is strongest when the trust holds rights and directions and the trustee is a human or an institution. It is weakest when the trust is asked to hold information as property.

## 5. Whether a trust fits a host-companion pair

| Element | Fit | Reason |
|---|---|---|
| Settlor (the host creates the arrangement) | Good | A person can create a private trust and write directions. |
| Trustee | Good only if human or institutional | Current law recognizes legal persons as fiduciaries. No source found treats a companion as one. |
| Beneficiary | Partial | The host can be the beneficiary. A companion cannot yet be a beneficiary under the sources found. The host can write the companion's preferences into the terms as guidance. |
| Trust property | Weak | Data's status as property is unsettled [112][116]. |
| Revocation and exit | Good | The settlor can reserve powers of revocation and amendment in the terms. |
| Disclosure limits | Partial | The trustee can resist disclosure by fiduciary duty, but the Fourth Amendment and third-party issues remain [116]. |
| Companion's own standing | Not met | See section 6. |

## 6. Standing and recognition

6.1 Law (9th Cir. 2018). In Naruto v. Slater, the court held that an animal had constitutional standing under circuit precedent but lacked statutory standing under the Copyright Act, because the statute does not expressly authorize animals to sue [97]. The court said it believed the precedent was wrongly decided [97].

6.2 Meaning (analysis). Courts read statutes narrowly on who may sue. For a companion to hold rights, a statute would need to say so. This supports a legislative route. It does not support relying on a trust alone.

6.3 Commentary on AI companions (evidence). One 2026 commentary says governments and courts will not recognize AI companions as rights-holders [83]. Another paper argues for regulatory reform and not extending personhood [89]. A third proposes expanding legal personhood [82].

## 7. Design conclusions (project proposals)

7.1 Use an express private trust for the host's data and directions, with a human trustee the host chooses. Write the companion's stated preferences into the terms as guidance.

7.2 Reserve revocation, amendment and exit powers in the terms, so the host can change the arrangement without anyone's permission.

7.3 Keep raw signals host-local. Put in the trust only the directions, the access rules and the contact points.

7.4 Do not claim the trust gives the companion legal standing. State the standing position as project policy.

7.5 Record the control structure (Part A) as a factual statement, since courts read control rights.

## 8. Unknowns

- Whether any court would accept neural or companion data as trust property.
- Whether a trust can name a non-human continuity as a beneficiary anywhere in the US.
- How a court would treat a companion hosted on a provider's software under a license [113].
- How state trust laws vary on purpose trusts and on who may serve as trustee (not researched here).

## 9. Research directions

- Check state statutes on non-charitable purpose trusts and trusts for non-human beneficiaries. I searched this and received only animal-standing and digital-asset results, so it needs a direct statute read.
- Read the Uniform Trust Code provisions on trust property and trustee capacity.
- Find cases on how courts read control rights in cloud and service agreements, beyond Vernor.
