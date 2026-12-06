from nomad.config.models.plugins import SchemaPackageEntryPoint


class CAWPILESchemaPackageEntryPoint(SchemaPackageEntryPoint):
    def load(self):
        from nomad_plugin_cawpile.schema_packages.schema_package import m_package

        return m_package


schema_package_entry_point = CAWPILESchemaPackageEntryPoint(
    name='CAWPILE schema',
    description='Record book metadata, reading activity, and CAWPILE scores.',
)
