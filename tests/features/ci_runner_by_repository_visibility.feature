@DEN-165 @UC-NEWS-02 @DEN-FS-02 @DEN-F02 @p0 @ci-visibility @security
Feature: Select free CI runner by repository visibility in den-shorts-worker
  As the owner operating the DEN delivery stream
  I want the CI workflow in COPUR/den-shorts-worker to select its runner from repository visibility
  So that public repositories run on free GitHub-hosted ubuntu-latest and private repositories restore free self-hosted runners

  @p0 @public @happy
  Scenario: Public repository routes the CI job to free ubuntu-latest
    Given the repository "COPUR/den-shorts-worker" has visibility "public"
    And ".github/workflows/ci.yml" (1 job) uses a visibility-based runs-on expression
    When GitHub Actions evaluates runner selection for a public repository event
    Then the CI job resolves runs-on to "ubuntu-latest"
    And no job targets a self-hosted or paid runner

  @p0 @private @happy
  Scenario: Private repository restores the free self-hosted runner without changing variables or registrations
    Given the repository "COPUR/den-shorts-worker" has visibility "private"
    When GitHub Actions evaluates runner selection for a private repository event
    Then the CI job in ".github/workflows/ci.yml" resolves runs-on to ["self-hosted", "linux", "copur-free"]
    And repository variables and self-hosted runner registrations remain unchanged

  @p0 @gates @negative
  Scenario: Existing quality gates are preserved and no hard-coded self-hosted runner remains
    Given ".github/workflows/ci.yml" is audited
    When the CI workflow guardrail test suite runs
    Then zero hard-coded self-hosted or copur-free runs-on entries remain in ".github/workflows/ci.yml"
    And every existing gate, test, journey test, required check name, coverage threshold, and security scan remains intact with zero tests deleted, skipped, or weakened
