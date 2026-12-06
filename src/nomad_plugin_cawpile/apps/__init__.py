from nomad.config.models.plugins import AppEntryPoint
from nomad.config.models.ui import App, Column

app_entry_point = AppEntryPoint(
    name='NewApp',
    description='New app entry point configuration.',
    app=App(
        label='NewApp',
        path='app',
        category='Examples',
        columns=[Column(search_quantity='entry_id')],
    ),
)
