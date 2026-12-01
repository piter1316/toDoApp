from .models import Car
from .service_plan import maintenance_rows


def maintenance_notifications(request):
    if not request.user.is_authenticated:
        return {'maintenance_notifications': []}

    alerts = []
    cars = Car.objects.filter(user=request.user, sold=False)
    for car in cars:
        for row in maintenance_rows(car):
            if row['status'] in ('soon', 'overdue'):
                alerts.append({
                    'car': car,
                    'name': row['item'].name,
                    'date': row['next_date'],
                    'mileage': row['next_mileage'],
                    'days_left': row['days_left'],
                    'km_left': row['km_left'],
                    'overdue': row['status'] == 'overdue',
                })
    return {'maintenance_notifications': alerts}
