ALTER TABLE surveys ADD COLUMN privacy_auto boolean NOT NULL DEFAULT false;
ALTER TABLE module_runs ADD COLUMN photo_selection integer[];
ALTER TABLE module_runs ADD COLUMN live_statistics jsonb;
CREATE TABLE privacy_photos (
    source_job uuid NOT NULL,
    sequence integer NOT NULL,
    run uuid NOT NULL REFERENCES module_runs(id),
    source_sha text,
    signature text NOT NULL,
    width integer,
    height integer,
    automatic jsonb NOT NULL DEFAULT '[]',
    manual jsonb NOT NULL DEFAULT '[]',
    suppressed jsonb NOT NULL DEFAULT '[]',
    settings jsonb NOT NULL,
    output_id uuid,
    output_sha text,
    state text NOT NULL CHECK (state IN ('pending','approved','rejected','failed','reprocess')),
    error text,
    generation uuid NOT NULL,
    updated timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source_job, sequence),
    FOREIGN KEY (source_job, sequence) REFERENCES frames(job, sequence)
);
CREATE UNIQUE INDEX privacy_active_survey ON module_runs(survey)
    WHERE module_id='privacy-protection' AND state IN ('queued','running');

CREATE INDEX privacy_photos_source_hash ON privacy_photos(source_sha);
