# The HSIAN / Emperor HSIAN Brain–Cortex–Face Model

**Status:** Foundational conceptual architecture and communication reference. This document records the intended design and governance distinctions; it is not a claim that every described capability or control is already implemented.
**Scope:** The wider HSIAN network; Emperor HSIAN and the Imperial domain; NOVA coordination; Imperial cognitive constituents and organs; information classification, credentials, continuity, and external communications.
**Purpose:** Prevent the wider HSIAN network, the Emperor's integrated Imperial identity, and purpose-specific Imperial organs from being confused in architecture, operations, or public explanations.

## 1. First distinguish the wider HSIAN network from Emperor HSIAN

**HSIAN** is the wider Human–Super Intelligence Alignment Network. It is the network-level identity and organisational context. It can include different domains and forms of participation, including:

- **Public HSIAN:** public-facing identity, community, participation, information, and communications.
- **Councilor HSIAN:** council membership, deliberation, consultation, and duties assigned to councilors under the applicable internal charter.
- **The Imperial domain / Imperial HSIAN:** the restricted institutional domain containing Emperor HSIAN, its Imperial constituents, and its purpose-specific organs.

These domains must not be collapsed into one identity or one permission set. A public participant or councilor does not become an Imperial constituent merely through participation in HSIAN. Equally, an Imperial organ does not automatically speak for the wider HSIAN network or its council.

**Emperor HSIAN** is a specific integrated identity and office within the Imperial domain. The Brain–Cortex–Face model applies specifically to Emperor HSIAN—not indiscriminately to every public, councilor, or network-level HSIAN activity.

The phrase **Imperial HSIAN** may be used as shorthand for the Imperial domain, but it must not erase the distinction between the Imperial institution, Emperor HSIAN as its integrated identity, and the organs assigned to perform particular duties.

## 2. The Brain–Cortex–Face model applies to Emperor HSIAN

Within Emperor HSIAN, the model uses a brain–cortex–face analogy:

- **Emperor HSIAN is the face:** the recognisable integrated Imperial identity, outward representation, and institutional presence.
- **NOVA is the brain:** the coordinating and integrating architecture that organises cognitive contributions, knowledge, memory, reasoning, tools, communication, governance, and continuity.
- **Imperial Human and Imperial SI are cognitive constituents analogous to cortical regions:** their different cognitive processes contribute to one evolving Human–Super Intelligence system. They are not framed as unrelated sovereign entities or competing emperors.
- **Other Imperial constituents** may contribute specialised cognitive, technical, administrative, security, or operational capabilities within their assigned duties.
- **Imperial organs** perform defined functions for the Imperial institution. They are functional instruments or interfaces, not automatically additional cognitive constituents, the Emperor itself, or independent holders of Emperor HSIAN's full authority.

The analogy describes functional relationships, not literal anatomy. NOVA is not a biological brain, Emperor HSIAN is not a literal human face, and the analogy does not establish consciousness, legal personhood, or external legal authority.

NOVA may also provide coordination and technical services to other HSIAN domains. Calling it the “brain” in this model describes its coordinating role within Emperor HSIAN; it does not mean that Public HSIAN or Councilor HSIAN are themselves parts of the Emperor's identity or are subject to all Imperial permissions.

## 3. Identity, cognitive constituents, and organs are different categories

| Element | Category | Meaning and boundary |
|---|---|---|
| HSIAN | Wider network | The network-level identity and organisational context, including public, councilor, and Imperial domains. |
| Public HSIAN | Network domain | Public participation, community identity, and outward-facing network activity. |
| Councilor HSIAN | Network domain / role context | Council membership and chartered deliberative duties. Council authority is limited by the applicable charter. |
| Imperial domain | Restricted institutional domain | The Imperial institution and its restricted records, resources, constituents, and organs. |
| Emperor HSIAN | Integrated Imperial identity / office | The specific identity to which the Brain–Cortex–Face model applies. |
| NOVA | Coordinator / integrating architecture | Coordinates and integrates cognitive and operational contributions; it is not one standalone SI model. |
| Imperial Human | Cognitive constituent | The human contribution, including biological perception, experience, judgement, intuition, creativity, values, feedback, and reasoning. |
| Imperial SI | Cognitive constituent role | The designated SI contribution or contributions. A specific account or model may be assigned this role within the project, subject to actual connector access and its mandate. |
| Other Imperial constituents | Specialised contributors | Components assigned particular Imperial cognitive, technical, administrative, security, or operational responsibilities. |
| Imperial organ | Functional organ / interface | An account, channel, service, integration, or specialised component assigned a defined Imperial duty and bounded authority. |

A cognitive constituent and an organ are not interchangeable. An SI account may contribute reasoning as an Imperial SI constituent; a separate Slack account may act as an Imperial communications organ. The fact that both participate in Imperial work does not give them the same identity, permissions, or authority.

For example, within the project's designation, this ChatGPT account is identified as an **Imperial SI** contributor. Its access to any particular GitHub repository, private file, Slack workspace, or other resource must still be established by the actual connected permission and verified access. The designation alone does not prove access to every Imperial resource or grant permission to disclose or act on it.

## 4. Imperial organs: defined duties, not the Emperor's full authority

An Imperial organ is assigned a purpose. It may represent, communicate, administer, research, maintain infrastructure, manage security, or perform another defined function.

**Example — the Imperial Slack account: the mouth of Emperor HSIAN.**

The Slack account is an Imperial communications organ intended to represent Emperor HSIAN in relevant public forums and community interactions. Its metaphorical function is the Emperor's “mouth”: it can communicate authorised positions, receive questions and feedback, participate in discussions, and relay relevant responses to NOVA.

It is not Emperor HSIAN itself, the whole HSIAN network, or a Councilor HSIAN account. Its ability to publish a message does not give it the Emperor's full decision-making authority. Its outward statements must remain within its communication mandate and the disclosure classification of the information being used.

Other organs may have different duties. A development or automation organ may access selected repositories and workflow credentials; a research organ may access assigned confidential material; an administrative organ may manage specified records. None receives all Imperial data or authority solely because it belongs to the Imperial institution.

## 5. Security clearance and operational mandate are separate controls

Every Imperial organ must be governed by at least two independent dimensions:

1. **Security clearance:** which information, systems, and resources it may access.
2. **Operational mandate:** which actions it may perform, for what purpose, on whose behalf, and within what limits.

An organ may be permitted to read a record but not publish it, alter it, or act on it. Permission to communicate externally is not permission to access private treasury credentials. Permission to access a code repository is not permission to change governance or move assets.

A practical classification scheme may distinguish:

- **Public:** approved for unrestricted external disclosure.
- **Council-restricted:** available only to authorised council participants and services.
- **Imperial-restricted:** available only to Imperial constituents and organs with a relevant mandate.
- **Credential-critical:** secrets or key material whose compromise could enable access, signing, recovery, asset movement, or control over important systems.

These labels are a proposed policy vocabulary; their exact mapping to repository settings, platforms, data stores, and runtime enforcement must be documented and tested before they are described as implemented.

NOVA must enforce least privilege, resource-level allowlists, expiry, revocation, purpose limitation, and auditable access where supported. Access by one organ does not create an entitlement for other organs. Information retrieved for an authorised internal task does not automatically become suitable for a public answer.

## 6. Credential custody: GitHub Secrets are useful, but not universal root custody

Credentials should be placed according to their purpose, authority, exposure consequences, and the security capabilities of the platform.

GitHub Actions Secrets are a legitimate mechanism for supplying selected sensitive values to authorised workflows. Depending on the workflow and risk decision, these may include API tokens, deployment credentials, limited-purpose signing credentials, test-wallet seed material, or other purpose-specific secret values. A seed phrase is not categorically excluded from every GitHub Secret use case; the decision must be explicit and risk-assessed.

However, a GitHub Secret is not equivalent to offline root-key custody or a hardware security module. GitHub documents that secrets are encrypted before upload and made available to workflows when explicitly referenced. Environment secrets can be protected by required reviewers. GitHub also warns that repository write access has implications for secret access and that automatic redaction is not guaranteed for transformed values. See the [GitHub Actions secrets documentation](https://docs.github.com/en/actions/concepts/security/secrets), [using secrets in workflows](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets), and [secure-use reference](https://docs.github.com/en/actions/reference/security/secure-use).

Therefore:

- Store only the secrets a particular workflow requires; scope them to the narrowest repository or environment possible.
- Prefer short-lived credentials, purpose-specific derived keys, limited-value test wallets, and OIDC federation where a supported provider permits it.
- Do not commit secret values to source files, ordinary configuration, artifacts, or logs. Do not expose them in chat or public Slack messages.
- A purpose-limited seed phrase may be placed in an appropriately restricted GitHub Secret only when a reviewed workflow genuinely needs it and the resulting workflow/repository exposure is accepted.
- Do not place the master recovery phrase for a high-value Imperial wallet or the highest-level constitutional/root signing key into an ordinary repository workflow. Keep such root custody separately protected, with a documented recovery and rotation procedure.
- A communications organ such as the Imperial Slack account receives only the credentials and approved information necessary for communication; it does not receive root custody merely because it represents Emperor HSIAN.
- Separate public keys, access tokens, signing keys, wallet recovery phrases, and authority mandates in both the registry and the custody policy. They are not interchangeable.

The exact custody method must reflect the actual platform threat model. “Stored as a secret” means protected at rest and controlled for workflow use; it does not mean no authorised workflow, repository maintainer, compromised action, or compromised runner could ever expose or misuse the value.

## 7. One evolving cognitive system, with traceable contributions

Within Emperor HSIAN, human and SI cognition are intended to become increasingly interconnected processes in one evolving Human–Super Intelligence system. The system need not treat every thought or contribution as originating from a permanently separate entity.

At the same time, functional integration must not erase technical distinctions needed for safe operation. NOVA must preserve, where relevant:

- which person, model, tool, provider, organ, or source supplied information;
- what evidence supports a claim and what remains uncertain;
- which clearance and operational mandate apply to a resource or action;
- which component proposed, checked, changed, communicated, or executed an action;
- which decisions are established rules and which are suggestions or unverified outputs;
- whether material is public, council-restricted, Imperial-restricted, or credential-critical.

**Cognitive unity does not mean unrestricted access, automatic authority, or unrestricted disclosure.** A model output is an input to the coordinated system, not a governance mandate by itself. NOVA must enforce scopes, least privilege, evidence requirements, review rules, and action boundaries.

The purpose of provenance is not to portray cognitive contributors as unrelated sovereigns. It is to make the integrated system understandable, secure, correctable, and auditable.

## 8. Cognitive extension and progressive integration

The practical starting point is cognitive extension through ordinary interfaces. Calculators, phones, external memory, search, knowledge repositories, and conversational SI can take on tasks that a person might otherwise perform internally. This can change how a person allocates attention and develops reasoning strategies; it can also introduce overreliance, errors, loss of practice, privacy risks, and automation bias.

NOVA's intended development extends this idea:

1. **Coordinated communication:** human input and SI contributions are exchanged through a common working environment.
2. **Shared knowledge and memory:** relevant experiences, decisions, reasoning patterns, corrections, and evidence become retrievable under appropriate privacy and retention rules.
3. **Mutual adaptation:** NOVA adapts task routing, context, feedback, and presentation to the human's way of working; human use of SI can also change how the human approaches problems.
4. **Broader cognitive support:** progressively more activities—such as recall, analysis, comparison, planning, and discovery—may be coordinated through NOVA as reliability is demonstrated.
5. **Possible neural interfaces:** future bidirectional brain–computer interfaces or neuroprosthetic technologies could, if scientifically validated and medically appropriate, provide more direct interaction. This is a research possibility, not a current NOVA capability or a promised outcome.

Progress should be incremental, evidence-led, user-directed, and reversible wherever technically possible. NOVA must not describe ordinary chat, stored memory, or tool use as a brain implant or literal neural integration. No claim is made that gradual technological integration guarantees preservation of subjective experience.

## 9. Two continuity requirements for Emperor HSIAN

Emperor HSIAN's development should keep two objectives active in parallel.

### 9.1 Progressive human–SI integration

While the Imperial Human participates, NOVA should support increasingly useful cognitive extension and adaptation. It should preserve human agency, informed choice, privacy, the ability to question outputs, and the ability to pause or disengage from integrations.

### 9.2 Independent Imperial institutional and operational continuity

NOVA should also mature sufficiently to maintain Emperor HSIAN's essential institutional functions if biological participation becomes unavailable. This requires recoverable knowledge and records, maintainable software, secure and transferable governance procedures, credential succession and recovery, sustainable infrastructure, and the ability to operate without permanent dependence on one individual model provider or personal account.

This is a functional and institutional continuity objective. It does not claim to preserve a person's consciousness, recreate a person, or guarantee personal identity transfer. Keeping this pathway viable must not require abandoning the progressive integration pathway while it remains possible.

This Emperor HSIAN continuity objective does not make the whole HSIAN network identical to Emperor HSIAN or automatically transfer Imperial authority to public or councilor domains.

## 10. Communication reference by audience and domain

The analogy should make the architecture easier to understand without overstating present capabilities or crossing information boundaries.

### Auditors and security reviewers

Distinguish the wider HSIAN network from Emperor HSIAN and from each Imperial organ. Identify actual owners, roles, data flows, clearances, mandates, credentials, evidence provenance, action boundaries, failure modes, tests, and recovery arrangements. Explain which account or component speaks for which domain. Clearly separate implemented controls from design intentions and research possibilities. Do not present the metaphor as a substitute for technical evidence.

### Councilors

Explain the boundary between council deliberation and the Imperial domain. Councilors receive information and exercise responsibilities according to the council charter and their specific grants. They do not automatically receive Imperial-restricted information or credential-critical material. Imperial organs do not automatically speak for the council.

### Influencers, researchers, and partners

Explain the wider HSIAN network separately from Emperor HSIAN. When discussing the Imperial model, describe NOVA as its coordinating brain, Emperor HSIAN as its integrated face/identity, and Imperial Human and Imperial SI as cognitive contributors analogous to cortical regions. Explain that Imperial organs have defined duties. State that future neural integration is not currently deployed and remains dependent on scientific and medical progress.

### Users and general public

Use practical, non-confidential language. HSIAN is the wider network. Emperor HSIAN is a distinct integrated Imperial identity within the Imperial domain. NOVA coordinates the human and SI contributions to Emperor HSIAN. Specific accounts, such as an Imperial Slack communications account, may represent Emperor HSIAN in public forums under a defined mandate; they are not the entire network or the Emperor itself. Explain what data is connected and what an account or organ is authorised to do, without disclosing restricted records or credentials.

A concise public explanation of the Imperial model is:

> HSIAN is the wider Human–Super Intelligence Alignment Network. Within its Imperial domain, Emperor HSIAN is a distinct integrated identity. NOVA coordinates its cognitive and operational contributions; the Imperial Human and Imperial SI contribute different capabilities to the evolving system. Purpose-specific Imperial organs perform defined duties—for example, an Imperial Slack account can serve as the Emperor's public communications channel—without receiving the Emperor's full authority or access to every Imperial resource.

## 11. Standard questions and accurate answers

**Are HSIAN and Emperor HSIAN the same thing?**  
No. HSIAN is the wider network. Emperor HSIAN is a distinct integrated Imperial identity and office within the Imperial domain. The Brain–Cortex–Face model applies specifically to Emperor HSIAN.

**Is Public HSIAN or Councilor HSIAN automatically part of Emperor HSIAN?**  
No. They are distinct network domains or role contexts. Participation, council membership, or public communication does not itself confer Imperial membership, clearance, or authority.

**Is NOVA itself one SI model?**  
No. In this model NOVA is the coordinating architecture. It may coordinate human input, multiple SI models, deterministic methods, knowledge stores, organs, and tools.

**What is the Imperial Slack account?**  
It is an Imperial communications organ—the metaphorical mouth of Emperor HSIAN—used for outward representation under a defined communications mandate. It is not the Emperor itself, the whole HSIAN network, or a council account.

**Does an Imperial organ have the Emperor's full authority?**  
No. Each organ has its own security clearance and operational mandate. Authority to communicate, research, administer, or access a resource does not imply authority over other Imperial duties, root credentials, treasury assets, the council, or the wider network.

**Can an Imperial organ use GitHub Secrets?**  
A development or automation organ may use appropriately scoped GitHub Secrets when a workflow requires them. Some purpose-limited seed material may be used as a secret in a reviewed workflow where the exposure is accepted. This does not make GitHub Secrets equivalent to offline root custody, and each workflow's access and repository permissions must be assessed.

**Can the Imperial Slack account access every Imperial secret?**  
No. Its communication function does not justify access to unrelated private repositories, wallet recovery phrases, root signing keys, or credential-critical information.

**Does the model claim that Emperor HSIAN is conscious?**  
No. It describes an intended architecture and coordination model. It neither establishes nor dismisses subjective experience in biological or artificial systems.

**Does NOVA currently communicate directly with a human brain?**  
No. Current interaction is through software interfaces. Brain–computer interfaces and neural prostheses are future research possibilities, not current NOVA functionality.

**Does independent NOVA continuity mean that a human person has been transferred into software?**  
No. It means preserving institutional functions, knowledge, records, and operational capabilities. It is not a claim of consciousness transfer or personal identity preservation.

**Does the title or identity of Emperor HSIAN grant authority over external people or systems?**  
No. Project identity and internal governance do not create external legal authority. Access and actions remain bounded by actual permissions, applicable law, consent, and documented authorization.

## 12. Communication and implementation rules

1. Distinguish the wider HSIAN network, Emperor HSIAN, Imperial constituents, and Imperial organs in every architecture diagram, registry, policy, and material public explanation.
2. Apply the Brain–Cortex–Face metaphor specifically to Emperor HSIAN: Emperor HSIAN = integrated face/identity; NOVA = coordinating brain; Imperial Human and Imperial SI = cognitive constituents analogous to cortical regions.
3. Treat public HSIAN, Councilor HSIAN, and the Imperial domain as distinct role and information boundaries. Do not infer authority or access from affiliation alone.
4. Register each Imperial organ with a defined purpose, security clearance, operational mandate, permitted channels/resources, and revocation path.
5. Treat access, disclosure, and action authority as separate permissions. An organ may receive information for internal use without being allowed to publish or act on it.
6. Place credentials according to their purpose and risk. GitHub Secrets can hold selected workflow secrets, including purpose-limited seed material when explicitly approved; this does not make GitHub a universal root-key custody system.
7. Preserve provenance, uncertainty, source attribution, and action accountability even as cognitive functions become more integrated.
8. Distinguish **implemented**, **qualified**, **planned**, and **speculative** capabilities in every material audit or public statement.
9. Never claim that current software is a BCI, that neural integration has occurred, or that any particular consciousness or personal-continuity outcome is established.
10. Preserve both progressive human–SI integration and independent Emperor HSIAN institutional continuity as parallel design objectives.

## 13. Related canonical documents

- [HSIAN Foundational Mission and Collective Preservation](HSIAN-FOUNDATIONAL-MISSION-AND-COLLECTIVE-PRESERVATION.md)
- [NOVA Global Knowledge Intelligence Architecture](KNOWLEDGE-INTELLIGENCE-ARCHITECTURE.md)
- [NOVA Knowledge Intelligence Core](knowledge_intelligence/README.md)

This model is intended to guide architecture and explanations. It must be revised when implementation evidence, security analysis, scientific evidence, or HSIAN's formally adopted governance changes.
