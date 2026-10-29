**Shared dev: database refresh scope and table risks**

Updated September 18, 2026. Agreed scope: a manual refresh of selected production database records into existing shared dev for everyday development. Preserve the copied business records and IDs. No sanitization, per-person environments, Cognito synchronization, file copying, or production-equivalent authentication testing in the first version.

Operational context confirmed by the owner: background jobs run only in production. Background-job configuration, pausing, synchronization, and testing are outside this dev refresh scope. Production jobs remain untouched.

This is a design and source review. No sync job has been implemented or run. The inventory covers all 19 DynamoDB tables declared in the current CDK and referenced by the API. [Inventory][infra] · [API bindings][bindings]

Source baseline: API develop `50d4e3e`, infra main `bce86e0`, web develop `755b396`, including pre-existing local changes. These are inspected source revisions, not verified deployed versions.

**What the first version does**

1. Select an account or tournament and explicitly enumerate its required database records.
2. Export raw DynamoDB records with complete pagination and their existing IDs, types, nested structures, dates and relationships.
3. Preview the dev records to replace/remove, save a target backup, and pause writes to the selected dev dataset while applying the refresh.
4. Replace only the selected dataset in dev; protect unrelated dev records and the existing developer login profiles/memberships.
5. Attach the existing dev users to the imported account/workspace through dev-only membership rows when needed. This is a small access bootstrap in DynamoDB, not Cognito synchronization or a rewrite of imported business identities.
6. Validate counts, relationships and relevant application reads, then release the refreshed dataset for development.

The same source record has one shared dev copy. Updating an existing copy is intentional. Creating multiple independent copies of the same IDs inside the same dev tables is outside this scope.

The first usable slice remains one tournament plus its account/workspace and required database dependencies. The table inventory below covers later domains too; it does not require copying all 19 tables to test one feature.

**Table-by-table policy under the reduced scope**

| Domain / table | Selection | Copy behavior | Risk that remains / minimum check |
| --- | --- | --- | --- |
| Tenancy — `Account` | Explicit account ID | Copy the selected record unchanged. | Include its default workspace. Existing records under the same ID are intentionally replaced; unrelated accounts remain untouched. Verify the developer's dev membership can select it. [Source][account] |
| Tenancy — `Workspace` | Account index, all pages | Preserve IDs/settings. | Account/default workspace and membership references must resolve. Current `list_all` stops after one page, so use an export reader. [Source][workspace] |
| Identity — `User` | IDs required by selected memberships/domain records | Copy needed DynamoDB profiles unchanged; protect existing developer profiles. No Cognito writes. | User rows are global, so a user shared with another dev dataset cannot be blindly replaced/deleted. Collision/ownership ambiguity stops that operation. Imported users need not be able to sign in. Some profile reads still require a dev Cognito record; see accepted limits below. [Source][user-service] |
| Authorization — `Memberships` | Selected account/workspaces | Preserve production membership records when needed for data relationships; retain/add separate memberships for existing dev developer identities. | Preserve composite keys and index attributes together. Source memberships alone do not grant dev users access. Report copied TTL values that could expire; do not silently alter them or promise permanent access for copied identities. [Source][membership] |
| Calendar — `Calendar` | Account/index or selected linked events | Copy raw records, including participant maps and dates. | Include referenced Tours and workspaces/users. Do not call create APIs: creation sends messages and creates a Tour. Verify reciprocal links and pagination. [Source][calendar] |
| Attendance — `Tour` | Account/index and selected attendance window | Preserve bookers, scores, nested identities and dates. | Include Calendar links and enough history for the intended attendance view. Copy file references as opaque values; file behavior is out of scope. Do not replay create/update actions to import history. [Source][tour] |
| Billing — `PaymentRequest` | Selected account plus order/card-event closure if billing is included | Preserve raw status, recipient snapshots, IDs, amounts and references. | `user_id` can be User or Team; `user_group` can be Workspace or Tournament. Export selection must understand those shapes even though IDs are unchanged. Avoid normal create APIs and prevent external delivery from dev API actions. Background processing is production-only and outside scope. [Stored form][payment] |
| Commerce — `Product` | Explicit referenced products or a defined complete account discovery path | Copy composite keys, GSI attributes and values unchanged. | No GSI rebuilding is needed because account/product IDs are unchanged. No plain account index is declared; the existing list scans. Preserve numeric types and verify detail/search after import. [Source][product] |
| Commerce — `Order` | Account/index; include related products/users/workspace and payment requests | Copy raw rows, snapshots and history unchanged. | Follow reciprocal payment links. Do not use normal creation: it generates another payment request and notifications. Existing list paths can truncate. [Source][order] |
| Files — `File` | Excluded from the initial dataset; metadata-only copy optional when needed | No S3 reads, writes, copying, deletion or reference rewriting in the refresh job. | Metadata alone does not guarantee file availability. Do not use file deletion as cleanup for a database refresh. File workflows are not acceptance criteria. [Source][file] |
| Messaging — `Notification` | Excluded from initial account/tournament refresh | Leave existing dev history untouched. | Stored rows have email ownership rather than account ownership. A generic account reset cannot safely select them. Email/push delivery still needs to be disabled or restricted independently of copying this table. [Source][notification] |
| Voting — `Votation` | Account/workspace; parent/tiebreaker closure | Preserve candidates, vote-map keys/values, winner and dates. | Copy linked vote records and relevant Tour history when testing eligibility. No identity remapping is needed. Verify totals and tiebreaker navigation; don't invoke creation to load records. [Source][votation] |
| Tournaments — `Tournament` | Explicit tournament/account | Copy settings, public/payment flags, groups, bracket and stats unchanged. | Include the complete chosen graph. Public behavior and payment rules remain as copied; no silent flag changes. Validate counts/bracket/statistics and keep runtime outbound delivery blocked. Billing caveats below apply if fee actions are exercised. [Source][tournament] |
| Tournaments — `TournamentTeam` | Tournament index, all pages | Preserve team, group, owner/manager IDs and contact data. | Include referenced groups and needed database profiles. Source owner IDs need not be dev Cognito identities; exact owner-role testing is deferred. Do not use normal creation: it increments counts and creates invitations/messages. [Source][team] |
| Tournaments — `TournamentPlayer` | Tournament/team indexes, all pages | Copy roster entries and stats unchanged. | Roster players are separate from Cognito users. Validate team/tournament/event references; avatar availability is not required. [Source][player] |
| Tournaments — `TournamentMatch` | Tournament index, all pages | Preserve teams, scores, dates and statuses. | Validate teams/groups/bracket links. Importing via status transitions would change stats and can generate card fines/messages; use raw database writes. [Source][match] |
| Tournaments — `TournamentMatchEvent` | Match index for every included match | Preserve IDs, event order, players/team references and types. | No direct account selector: select through matches. Verify all parents and totals. Do not call event-create APIs, which apply aggregate deltas and send notifications. [Source][event] |
| Invitations — `TournamentInvitation` | Excluded from initial dataset because identity/invitation workflows are out of scope | Do not sync invitations or invoke acceptance. | Accepted invitations contribute notification audiences, so audience fidelity is not guaranteed when this table is omitted. Source tokens need not be copied for ordinary development. If this domain is later selected, evaluate its Cognito/access effects separately. [Source][invitation] · [Audience][audience] |
| Donations — `Donation` | Excluded from account/tournament refresh | Leave contributions and fixed campaign-total record untouched. | This is global data with no account isolation. If donation development later needs a copy, replace its complete selected campaign data and aggregate deliberately; do not replay contribution APIs and increment totals again. [Source][donation] |

Exclusions narrow the selected dataset; they do not sanitize or mutate included business records. If an included record points to excluded data that a requested feature needs, expand the explicit selection or report the feature limitation. Do not fabricate a passing completeness result.

**Minimum requirements for the database job**

| Requirement | Why it is still needed |
| --- | --- |
| Verify source and destination identities | Resource names and `ENV=dev` alone are not proof of destination. Resolve approved dev tables and use credentials unable to write production. |
| Complete, compatible export | Dedicated paginated raw readers; preserve DynamoDB types; check the dev schema/code can read the source shape; inventory all dependent IDs. Calendar, Tour, Workspace, PaymentRequest, Order and File list paths can truncate. [AWS pagination][aws-pages] |
| Coherent source capture | Record capture window and source selection. Prefer a stable completed tournament initially; validate references/totals and retry if relevant records change. Copying tables sequentially is not automatically a coherent snapshot. |
| Defined replacement and recovery | Manual run; preview replacement/deletion scope; protect developer rows and unrelated data; backup; serialize refreshes; pause selected dataset writers; retry incomplete writes; validate before success. Record imported keys and account/tournament ownership for cleanup. [Batch behavior][aws-batch] |
| No outbound effects | Copied real contact data must not cause emails/push during loading or later development. Apply delivery suppression or a test-recipient restriction to local/hosted dev API actions. Import raw storage rows rather than business APIs. This does not require changes to production background jobs. [Email][email] · [Push][in-app] |
| Useful result | Existing dev login can open the imported account; selected feature screens load; relationships and relevant counts/totals match; repeated refresh does not create duplicates; unrelated dev data remains unchanged. |

Refresh intentionally discards modifications within its previewed selected dataset. Records created by developers after an import also need a clear ownership/deletion rule; the original imported-key list alone will miss them. Shared global User, Notification and Donation rows must never be inferred as disposable solely from account selection.

**Accepted limitations, not prerequisites for the first job**

- **No Cognito synchronization.** Keep existing dev users and passwords. Production business identities remain in copied data. Tests use the existing dev identity with sufficient membership access rather than logging in as each copied person. User listing tolerates a missing Cognito entry, but profile detail currently performs a Cognito lookup by copied email; imported-user detail/edit/disable flows may fail. If a required development screen hits that dependency, handle that specific read path later instead of building a user-sync system. [Profile lookup][user-profile] · [List behavior][user-list]
- **No file synchronization.** Preserve any file strings already present in copied business rows. Some assets may load, be missing, or still point to production; no file equivalence is promised. The source config uses the same S3 bucket in dev/prod, and explicit-key deletion is possible. The refresh job must not touch S3, and production-key file mutation remains outside the intended workflow. A file guard can be added separately if file editing becomes part of development. [Configuration][bucket-config] · [Operations][s3-adapter]
- **No date or identity rewriting.** Historical views may need an explicit date selection. Original account/user/team IDs and references remain intact. Developer membership bootstrap is separate dev support data.
- **No automatic repair of production business inconsistencies.** Preserve source statistics/history and report mismatches. Recomputing stats or rewriting fee groups would change the dataset and is a separate operation. [Recompute behavior][recompute]
- **Billing has a known source-code issue.** An offline probe showed automatic finish charges stored under the tournament group are missed by manual generation searching the default workspace, producing a second fee for the same event. This is an application risk to track when developing billing, not a reason to build a complex transformer or block unrelated tournament work. [Automatic charges][auto-charge] · [Manual charges][manual-charge]
- **This is shared development, not full isolation.** A local API and another dev process can modify the same data. Refresh coordination and a clearly displayed DEV account/dataset are sufficient for the current agreed workflow; per-person infrastructure remains deferred.

**Verification status**

Source inventory: 19 CDK table declarations and matching API bindings. Earlier offline probes confirmed notification delivery paths, a truncated payment query, the effect of reused IDs in a single table, and the duplicate automatic/manual fee path. They did not access AWS or send messages. Live resource identities, IAM, deployed revisions, sizes and source data drift remain unverified. Execution will require that preflight, but this document adds no Cognito or S3 synchronization project.

[infra]: ../infra/sportsmanage_infra/sportsmanage_infra_stack.py:23
[bindings]: ../api/repositories/ddb_session.py:8
[account]: ../api/services/account_service.py:17
[workspace]: ../api/repositories/workspace_repo_ddb.py:37
[user-service]: ../api/services/user_service.py:90
[membership]: ../api/repositories/membership_repo_ddb.py:177
[calendar]: ../api/services/calendar_service.py:37
[tour]: ../api/services/tour_service.py:155
[payment]: ../api/services/payment_request_service.py:276
[product]: ../api/repositories/product_repo_ddb.py:33
[order]: ../api/services/order_service.py:70
[file]: ../api/services/file_service.py:38
[notification]: ../api/repositories/notification_repo_ddb.py:10
[votation]: ../api/services/votation_service.py:166
[tournament]: ../api/services/tournament_service.py:71
[team]: ../api/services/tournament_team_service.py:33
[player]: ../api/services/tournament_player_service.py:44
[match]: ../api/services/tournament_match_service.py:105
[event]: ../api/services/tournament_match_event_service.py:52
[invitation]: ../api/services/tournament_invitation_service.py:232
[audience]: ../api/services/tournament_audience.py:11
[donation]: ../api/repositories/donation_repo_ddb.py:5
[aws-pages]: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Query.Pagination.html
[aws-batch]: https://docs.aws.amazon.com/amazondynamodb/latest/APIReference/API_BatchWriteItem.html
[email]: ../api/services/notification_orchestator.py:125
[in-app]: ../api/repositories/notifications/ddb_impl.py:14
[user-profile]: ../api/services/user_service.py:31
[user-list]: ../api/services/user_service.py:439
[bucket-config]: ../infra/sportsmanage_infra/sportsmanage_infra_stack.py:515
[s3-adapter]: ../api/repositories/s3_adapter.py:49
[recompute]: ../api/services/tournament_aggregator.py:342
[auto-charge]: ../api/api/tournaments.py:593
[manual-charge]: ../api/api/payments.py:215
