import calendar
from datetime import date, timedelta

from django.utils import timezone
from .models import Fuel, Service, MaintenanceItem, ServiceMaintenance


def add_months(start, months):
    month_index = start.year * 12 + start.month - 1 + months
    year, m0 = divmod(month_index, 12)
    month = m0 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def current_mileage(car):
    # W pierwszej kolejnosci ostatni datowany zapis; fallback: licznik przy zakupie.
    fuel = Fuel.objects.filter(car_id=car, mileage__isnull=False).order_by('-date', '-pk').first()
    service = Service.objects.filter(car_id=car, mileage__isnull=False).order_by('-date', '-pk').first()
    records = [v for v in (fuel, service) if v]
    return max(records, key=lambda v: (v.date, v.pk)).mileage if records else car.mileage


def maintenance_rows(car, mileage=None, today=None):
    today = today or timezone.localdate()
    mileage = current_mileage(car) if mileage is None else mileage
    items = list(MaintenanceItem.objects.filter(car=car, active=True))
    links = (ServiceMaintenance.objects.filter(item__in=items)
             .select_related('service', 'item').order_by('service__date', 'service__pk'))
    latest = {}
    for link in links:
        latest[link.item_id] = link.service
    rows = []
    for item in items:
        last = latest.get(item.pk)
        # Podana recznie historia jest tylko awaryjnym punktem odniesienia.
        last_date = last.date if last else item.initial_date
        last_km = last.mileage if last and last.mileage is not None else (item.initial_mileage if not last else None)
        next_date = add_months(last_date, item.interval_months) if last_date and item.interval_months else None
        next_km = last_km + item.interval_km if last_km is not None and item.interval_km else None
        days_left = (next_date - today).days if next_date else None
        km_left = (next_km - mileage) if next_km is not None and mileage is not None else None
        overdue = (days_left is not None and days_left < 0) or (km_left is not None and km_left <= 0)
        soon = (days_left is not None and days_left <= 30) or (km_left is not None and km_left <= 1000)
        if overdue:
            status = 'overdue'
        elif soon:
            status = 'soon'
        elif next_date is None and next_km is None:
            status = 'unknown'
        else:
            status = 'ok'
        rows.append(dict(item=item, last=last, last_date=last_date, last_mileage=last_km,
                         next_date=next_date, next_mileage=next_km, days_left=days_left,
                         km_left=km_left, status=status))
    order = {'overdue': 0, 'soon': 1, 'unknown': 2, 'ok': 3}
    rows.sort(key=lambda r: (order[r['status']], r['next_date'] or date.max, r['item'].name))
    return rows
