# The formulas (DAX)

Every number on the dashboard comes from one of these measures. They live in the `Jobs` table of the model.

## Jobs

**Jobs**: New job posts. The report leaves out reposts and roles we do not follow.

```dax
COUNTROWS ( 'Jobs' )
```

**Jobs Open to PH**: Jobs that people in the Philippines can apply for, going by the place the job board gives.

```dax
CALCULATE ( [Jobs], 'Jobs'[Open to Philippines] = "Yes" )
```

**Other Jobs**: All jobs that are not clearly open to the Philippines.

```dax
[Jobs] - [Jobs Open to PH]
```

**Companies**: Companies with at least one job.

```dax
DISTINCTCOUNT ( 'Jobs'[Company Key] )
```

**Latest Post Date**: Day of the newest job post.

```dax
MAXX ( 'Jobs', RELATED ( 'Calendar'[Date] ) )
```

**Roles Hired**: The roles a company is hiring for.

```dax
CONCATENATEX ( CALCULATETABLE ( VALUES ( 'Role'[Role] ), 'Jobs' ), 'Role'[Role], ", ", 'Role'[Role] )
```

## Skills

**Jobs With Skill**: Jobs that ask for the skill.

```dax
DISTINCTCOUNT ( 'Job Skills'[Job Key] )
```

**Skill Share**: Percent of jobs that ask for the skill.

```dax
DIVIDE ( [Jobs With Skill], CALCULATE ( [Jobs], REMOVEFILTERS ( 'Skill' ) ) )
```

**Skill Rank**: 1 = asked for most. Used to show only the top skills.

```dax
RANKX ( ALLSELECTED ( 'Skill'[Skill] ), CALCULATE ( [Jobs With Skill], ALLSELECTED ( 'Role' ) ) )
```

## Places

**Jobs In Place**: Jobs open to people in this place. One job can be open to many places.

```dax
DISTINCTCOUNT ( 'Job Places'[Job Key] )
```

**Place Rank**: 1 = most jobs. Used to show only the top places.

```dax
RANKX ( ALLSELECTED ( 'Place'[Place] ), [Jobs In Place] )
```

## Pay

**Median Pay**: Half of the jobs pay more, half pay less. US dollars per year.

```dax
MEDIAN ( 'Jobs'[Salary] )
```

**Jobs With Pay**: Jobs with a salary we can use.

```dax
COUNT ( 'Jobs'[Salary] )
```

**Median Pay Text**: The median, or 'too few' when fewer than 5 jobs give a salary.

```dax
VAR vSalaries = [Jobs With Pay]
RETURN
    SWITCH (
        TRUE (),
        vSalaries = 0, BLANK (),
        vSalaries < 5, "too few",
        FORMAT ( [Median Pay], "$#,##0" )
    )
```

**US Median**

```dax
CALCULATE ( [Median Pay Text], 'Jobs'[Open to US] = "Open to the US" )
```

**US Jobs With Pay**

```dax
CALCULATE ( [Jobs With Pay], 'Jobs'[Open to US] = "Open to the US" )
```

**Not US Median**

```dax
CALCULATE ( [Median Pay Text], 'Jobs'[Open to US] = "Not open to the US" )
```

**Not US Jobs With Pay**

```dax
CALCULATE ( [Jobs With Pay], 'Jobs'[Open to US] = "Not open to the US" )
```

**Dot Position**: Only spreads the dots, so they do not cover each other.

```dax
MAX ( 'Jobs'[Dot Height] )
```

**Company Name**: For the tooltip of a dot.

```dax
SELECTEDVALUE ( 'Company'[Company], "Many companies" )
```

**Role Name**: For the tooltip of a dot.

```dax
SELECTEDVALUE ( 'Role'[Role], "Many roles" )
```

## Text

**Hero**

```dax
FORMAT ( [Jobs Open to PH] + 0, "#,##0" ) & " of " & FORMAT ( [Jobs] + 0, "#,##0" )
```

**Hero Alt Text**

```dax
[Hero] & " jobs are open to people in the Philippines. Each square is one job."
```

**Latest Post Text**

```dax
"Latest post: " & FORMAT ( [Latest Post Date], "mmmm d, yyyy" )
```

**Title Roles**

```dax
VAR vBest = TOPN ( 1, VALUES ( 'Role'[Role] ), [Jobs], DESC, 'Role'[Role], ASC )
VAR vBestName = MAXX ( vBest, 'Role'[Role] )
RETURN
    SWITCH (
        TRUE (),
        ISBLANK ( [Jobs] ), "No jobs for this choice",
        HASONEVALUE ( 'Role'[Role] ), vBestName & ": " & FORMAT ( [Jobs], "#,##0" ) & " openings",
        vBestName & " has the most openings"
    )
```

**Title Skills**

```dax
VAR vBest = TOPN ( 1, VALUES ( 'Skill'[Skill] ), [Jobs With Skill], DESC, 'Skill'[Skill], ASC )
VAR vBestName = MAXX ( vBest, 'Skill'[Skill] )
VAR vShare = MAXX ( vBest, [Skill Share] )
RETURN
    IF ( ISBLANK ( vShare ), "No skills for this choice", vBestName & " is in " & FORMAT ( vShare, "0%" ) & " of jobs" )
```

**Title Pay**

```dax
IF (
    [US Jobs With Pay] >= 5 && [Not US Jobs With Pay] >= 5,
    "Median pay: " & [US Median] & " when a job is open to the US, " & [Not US Median] & " when it is not",
    "Each dot is one job. This choice has too few salaries to compare"
)
```

**US Pay Text**

```dax
IF ( [US Jobs With Pay] >= 5, [US Median], "Too few" )
```

**US Pay Note**

```dax
"median salary when the job is open to the US (" & FORMAT ( [US Jobs With Pay] + 0, "#,##0" ) & " jobs)"
```

**Not US Pay Text**

```dax
IF ( [Not US Jobs With Pay] >= 5, [Not US Median], "Too few" )
```

**Not US Pay Note**

```dax
"median salary when it is not (" & FORMAT ( [Not US Jobs With Pay] + 0, "#,##0" ) & " jobs)"
```

**Pay Note**

```dax
FORMAT ( [Jobs With Pay] + 0, "#,##0" ) & " of " & FORMAT ( [Jobs] + 0, "#,##0" ) & " jobs give a salary we can use."
```

**Title Companies**

```dax
FORMAT ( [Companies] + 0, "#,##0" ) & " companies posted these " & FORMAT ( [Jobs] + 0, "#,##0" ) & " jobs"
```

**Title Places**

```dax
VAR vBest = TOPN ( 1, VALUES ( 'Place'[Place] ), [Jobs In Place], DESC, 'Place'[Place], ASC )
VAR vBestName = MAXX ( vBest, 'Place'[Place] )
VAR vShare = DIVIDE ( MAXX ( vBest, [Jobs In Place] ), CALCULATE ( [Jobs], REMOVEFILTERS ( 'Place' ) ) )
RETURN
    IF ( ISBLANK ( vShare ), "No places for this choice", vBestName & ": " & FORMAT ( vShare, "0%" ) & " of jobs" )
```

## Pictures

`Hero Picture` draws the big number and `Job Grid` draws one square per job. Both build a small SVG picture
as text, so they change with the filters. They are long, so read them in the model.
