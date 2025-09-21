#include <stdio.h>
#include <stdlib.h>
#include <inttypes.h>

#include "app_metadata.h"

static void write_json(FILE *fp)
{
    app_metadata_info_t info = {0};
    AppMetadata_GetInfo(&info);

    size_t count = 0u;
    const app_variable_descriptor_t *vars = AppMetadata_GetVariables(&count);

    fprintf(fp, "{\n");
    fprintf(fp, "  \"version\": \"%s\",\n", info.version);
    fprintf(fp, "  \"device\": {\"id\": \"%s\", \"role\": \"%s\"},\n", info.device_id, info.device_role);
    fprintf(fp, "  \"generated_project_crc\": %" PRIu32 ",\n", info.project_crc);
    fprintf(fp, "  \"variables\": [\n");

    for (size_t i = 0u; i < count; ++i) {
        const app_variable_descriptor_t *desc = &vars[i];
        fprintf(fp, "    {\n");
        fprintf(fp, "      \"id\": %u,\n", (unsigned)desc->id);
        fprintf(fp, "      \"name\": \"%s\",\n", desc->name ? desc->name : "");
        fprintf(fp, "      \"storage_bytes\": %u,\n", (unsigned)desc->storage_bytes);
        fprintf(fp, "      \"type\": %d,\n", (int)desc->type);
        fprintf(fp, "      \"gain\": %.6f,\n", (double)desc->gain);
        fprintf(fp, "      \"offset\": %.6f,\n", (double)desc->offset);
        fprintf(fp, "      \"rate_hz\": %u,\n", (unsigned)desc->rate_hz);
        fprintf(fp, "      \"flags\": %u,\n", (unsigned)desc->flags);
        fprintf(fp, "      \"unit\": \"%s\",\n", desc->unit ? desc->unit : "");
        fprintf(fp, "      \"path\": \"%s\",\n", desc->path ? desc->path : "");
        fprintf(fp, "      \"description\": \"%s\",\n", desc->description ? desc->description : "");
        fprintf(fp, "      \"default\": %.6f,\n", (double)desc->default_value);
        fprintf(fp, "      \"min\": %.6f,\n", (double)desc->minimum_value);
        fprintf(fp, "      \"max\": %.6f\n", (double)desc->maximum_value);
        fprintf(fp, "    }%s\n", (i + 1u) < count ? "," : "");
    }

    fprintf(fp, "  ]\n");
    fprintf(fp, "}\n");
}

int main(int argc, char **argv)
{
    const char *output_path = (argc > 1) ? argv[1] : "stm_metadata.json";

    FILE *fp = fopen(output_path, "w");
    if (fp == NULL) {
        perror("fopen");
        return EXIT_FAILURE;
    }

    write_json(fp);

    if (fclose(fp) != 0) {
        perror("fclose");
        return EXIT_FAILURE;
    }

    fprintf(stdout, "Metadata written to %s\n", output_path);
    return EXIT_SUCCESS;
}

