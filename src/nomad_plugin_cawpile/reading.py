"""Date-only reading records and edition page defaults."""

from datetime import date

DATE_FIELDS = ('started_on', 'ended_on', 'reported_month')


def calendar_date(value):
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.isoformat() == value else None


def calendar_month(value):
    return calendar_date(f'{value}-01') if value else None


def reading_date_errors(reading):
    start = calendar_date(reading.get('started_on'))
    end = calendar_date(reading.get('ended_on'))
    errors = {}
    if reading.get('started_on') not in (None, '') and start is None:
        errors['started_on'] = 'Enter a valid start date in YYYY-MM-DD format.'
    if reading.get('ended_on') not in (None, '') and end is None:
        errors['ended_on'] = 'Enter a valid finish or stop date in YYYY-MM-DD format.'
    elif start and end and end < start:
        errors['ended_on'] = (
            'The finish or stop date must be on or after the start date.'
        )
    month = reading.get('reported_month')
    if month not in (None, '') and calendar_month(month) is None:
        errors['reported_month'] = 'Enter a valid reading month in YYYY-MM format.'
    return errors


def catalogue_pages_owned(reading):
    count = reading.get('pages_read')
    return count is not None and reading.get('page_count_origin') == {
        'catalogue': count
    }


def edition_page_plan(reading, count):
    """Only a Finished reading receives an automatic total."""
    suggestion = count if type(count) is int and count > 0 else None
    current = reading.get('pages_read')
    owned = catalogue_pages_owned(reading)
    manual = not owned and (
        current is not None or reading.get('page_count_origin') == {'manual': True}
    )
    proposed = suggestion if reading.get('status') == 'Finished' else None
    return {
        'suggestion': suggestion,
        'previous': current,
        'value': current if manual else proposed,
        'owned': owned,
        'manual': manual,
    }
