# Help Wanted: the Power BI dashboard

Four pages that answer the questions of this project. The design follows an old newspaper job page:
paper, black ink, and one red pen. Red is used for one thing only: jobs open to people in the Philippines.

![Overview page](overview.png)

**Skills:** which skills are asked for most, and which role asks for them.

![Skills page](skills.png)

**Pay:** each dot is one job with a salary.

![Pay page](pay.png)

**Who's hiring:** companies, places, and the warehouse checks.

![Who's hiring page](whos-hiring.png)

*Pictures from December 25, 2026.*

## Choices worth knowing

- **The place comes before the role on the Pay page.** Pay depends mostly on where the job is open, so
  comparing roles alone would mislead.
- **Groups with fewer than 5 salaries say "too few"**, because one job would decide the result.
- **A job open to "Anywhere" also counts as open to the US.**
- **Reposts and roles this project does not follow are left out** by a report filter.
- **There is no trend chart yet.** Only full weeks can be compared, and the first one ends on January 3, 2027.
- **The dashboard has a read-only login** that sees only the warehouse, not the raw or clean data.

The formulas are in [measures.md](measures.md).

## Open it

You need Power BI Desktop and your own copy of the database (see the [main page](../README.md)).

1. **Login.** Run this in the Supabase SQL editor, with your own password. Then delete the query, so the
   password is not saved there.

   ```sql
   create role powerbi_reader with login password 'TYPE-A-NEW-PASSWORD-HERE';
   grant usage on schema warehouse to powerbi_reader;
   grant select on all tables in schema warehouse to powerbi_reader;
   ```

2. **Certificate.** In Supabase, open **Database Settings > SSL Configuration** and download the certificate.
   Install it in Windows under **Trusted Root Certification Authorities**. This keeps the connection encrypted.
3. **Files.** Download `HelpWanted.zip`, unzip it, and open `HelpWanted.pbip`.
4. **Address.** Go to **Transform data > Edit parameters** and enter the address of your Session pooler.
5. **Refresh.** Choose **Database** and sign in as `powerbi_reader.your-project-id`.

Tables load one at a time, because Supabase's Session pooler allows only 15 connections by default. Loading
all nine at once went over that limit.
