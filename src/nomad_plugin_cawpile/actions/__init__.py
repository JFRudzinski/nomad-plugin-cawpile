"""Reusable NOMAD action entry point for bibliographic lookup."""

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from nomad.actions import TaskQueue
    from nomad.config.models.plugins import ActionEntryPoint

ACTION_ID = 'nomad_plugin_cawpile.actions:book_metadata_action'


class BookMetadataActionEntryPoint(ActionEntryPoint):
    user_agent: str = (
        'nomad-plugin-cawpile/0.1 (https://github.com/JFRudzinski/nomad-plugin-cawpile)'
    )

    def load(self):
        from nomad.actions import Action

        from nomad_plugin_cawpile.actions.lookup import BookLookupWorkflow, lookup_books

        return Action(
            task_queue=self.task_queue,
            workflow=BookLookupWorkflow,
            activities=[lookup_books],
        )


book_metadata_action = BookMetadataActionEntryPoint(
    name='Find book metadata',
    description='Search Open Library, list editions, or resolve a selected book. Returns proposals without changing entries.',
    task_queue=TaskQueue.CPU,
)
