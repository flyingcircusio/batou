import os
import threading
import time

import pytest

from batou._output import output
from batou.deploy import ComponentDeploymentError, Deployment
from batou.host import Host
from batou.tests.ellipsis import Ellipsis
from batou.utils import Timer


def test_main_with_errors(capsys):
    os.chdir("examples/errors")

    from batou.deploy import main

    with pytest.raises(SystemExit) as r:
        main(
            environment="errors",
            platform=None,
            timeout=None,
            dirty=False,
            consistency_only=False,
            predict_only=False,
            check_and_predict_local=False,
            jobs=None,
            ignore_hosts=set(),
            provision_rebuild=False,
        )

    assert r.value.code == 1

    out, err = capsys.readouterr()
    assert err == ""
    # save the output to a file to compare it with the expected output
    assert out == Ellipsis(
        """\
batou/... (cpython 3...)
... Preparing ...
📦 main: Loading environment `errors`...
🔍 main: Verifying repository ...
🔑 main: Loading secrets ...

ERROR: Failed loading component file
           File: .../examples/errors/components/component5/component.py
      Exception: invalid syntax (component.py, line 1)
Traceback (simplified, most recent call last):
<no-non-remote-internal-traceback-lines-found>

ERROR: Failed loading component file
           File: .../examples/errors/components/component6/component.py
      Exception: No module named 'asdf'
Traceback (simplified, most recent call last):
  File ".../examples/errors/components/component6/component.py", line 1, in <module>
    import asdf  # noqa: F401 import unused
...
ERROR: Missing component
      Component: missingcomponent

ERROR: Superfluous section in environment configuration
        Section: superfluoussection

ERROR: Override section for unknown component found
      Component: nonexisting-component-section

ERROR: Attribute override found both in environment and secrets
      Component: component1
      Attribute: my_attribute

ERROR: Secrets section for unknown component found
      Component: another-nonexisting-component-section
... DEPLOYMENT FAILED (during load) ...
"""
    )  # noqa: E501 line too long


def test_main_fails_if_no_host_in_environment(capsys):
    os.chdir("examples/errorsnohost")

    from batou.deploy import main

    with pytest.raises(SystemExit) as r:
        main(
            environment="errorsnohost",
            platform=None,
            timeout=None,
            dirty=False,
            consistency_only=False,
            predict_only=False,
            check_and_predict_local=False,
            jobs=None,
            ignore_hosts=set(),
            provision_rebuild=False,
        )

    assert r.value.code == 1

    out, err = capsys.readouterr()
    assert err == ""
    assert out == Ellipsis(
        """\
batou/... (cpython 3...)
... Preparing ...
📦 main: Loading environment `errorsnohost`...
🔍 main: Verifying repository ...
🔑 main: Loading secrets ...
... Connecting hosts and configuring model ... ...

ERROR: No host found in environment.
... DEPLOYMENT FAILED (during connect) ...
"""
    )  # noqa: E501 line too long


class FakeHost(Host):
    """Stand-in for a host: records "deployed" components instead of
    talking to a remote agent."""

    def __init__(self, environment, behaviours, dependencies):
        # behaviours: {component: callable to run when it gets deployed}
        # dependencies: {component: [components it depends on]}
        super().__init__("host", environment)
        self.behaviours = behaviours
        self.dependencies = dependencies
        self.calls = []
        self._lock = threading.Lock()

    def deploy_component(self, component, predict_only):
        with self._lock:
            self.calls.append(component)
        behaviour = self.behaviours.get(component)
        if behaviour is not None:
            behaviour()

    def root_dependencies(self):
        # Like the real RPC: a fresh copy on every call.
        return {
            (self.name, component): {
                "dependencies": [(self.name, dep) for dep in deps],
                "ignore": False,
            }
            for component, deps in self.dependencies.items()
        }


def setup_deployment(jobs, behaviours, dependencies):
    """A deployment working on a single fake host named "host"."""
    deployment = Deployment(
        environment="test",
        platform=None,
        timeout=None,
        dirty=False,
        jobs=jobs,
    )
    host = FakeHost(deployment.environment, behaviours, dependencies)
    deployment.environment.hosts = {"host": host}
    return deployment, host


def assert_released(deployment):
    """The event loop is closed and the executor does not accept work."""
    assert deployment.loop.is_closed()
    with pytest.raises(RuntimeError):
        deployment.taskpool.submit(int)


def test_deploy_runs_components_in_dependency_order():
    deployment, host = setup_deployment(
        jobs=2,
        behaviours={},
        dependencies={"a": [], "b": ["a"], "c": ["a"], "d": ["b", "c"]},
    )

    deployment.deploy()

    assert sorted(host.calls) == ["a", "b", "c", "d"]
    assert host.calls.index("a") < host.calls.index("b") < host.calls.index("d")
    assert host.calls.index("c") < host.calls.index("d")
    assert deployment.errors == []
    assert_released(deployment)


def test_deploy_fails_if_component_scheduled_during_the_run_fails():
    """#359: the error of a component that got scheduled while other
    components were still being deployed used to get lost."""
    failed = threading.Event()

    def fail():
        failed.set()
        raise RuntimeError("host: Remote exception encountered.")

    deployment, host = setup_deployment(
        jobs=2,
        behaviours={"slow": lambda: failed.wait(5), "fail": fail},
        dependencies={"a": [], "slow": [], "fail": ["a"], "never": ["fail"]},
    )

    with pytest.raises(ComponentDeploymentError) as e:
        deployment.deploy()

    assert sorted(host.calls) == ["a", "fail", "slow"]
    assert host.calls.index("slow") < host.calls.index("fail")
    assert [(h, c) for h, c, _ in e.value.errors] == [("host", "fail")]
    assert str(e.value.errors[0][2]) == "host: Remote exception encountered."
    assert e.value.not_deployed == [("host", "never")]
    assert_released(deployment)


def test_deploy_does_not_start_queued_components_after_an_error():
    """#386: components waiting for a free job used to be deployed even
    after another component had failed."""

    def fail():
        raise RuntimeError("host: Remote exception encountered.")

    deployment, host = setup_deployment(
        jobs=1,
        behaviours={"fail": fail},
        dependencies={"fail": [], "queued": [], "later": ["queued"]},
    )

    with pytest.raises(ComponentDeploymentError) as e:
        deployment.deploy()

    assert host.calls == ["fail"]
    assert e.value.not_deployed == [("host", "later"), ("host", "queued")]
    assert_released(deployment)


def test_deploy_leaves_running_components_to_finish_after_an_error():
    """Components that are already running on a host when another one
    fails must not be cut off: that could leave the host in an undefined
    state."""
    running = threading.Event()
    failed = threading.Event()
    finished = threading.Event()

    def fail():
        running.wait(5)  # only fail once the other component is running
        failed.set()
        raise RuntimeError("host: Remote exception encountered.")

    def run_a_while():
        running.set()
        failed.wait(5)
        time.sleep(0.1)
        finished.set()

    deployment, host = setup_deployment(
        jobs=2,
        behaviours={"fail": fail, "running": run_a_while},
        dependencies={"fail": [], "running": [], "queued": []},
    )

    with pytest.raises(ComponentDeploymentError) as e:
        deployment.deploy()

    # deploy() did not return before the running component ended
    assert finished.is_set()
    assert sorted(host.calls) == ["fail", "running"]
    assert e.value.not_deployed == [("host", "queued")]


def test_deploy_reports_every_failed_component():
    started = threading.Event()

    def fail_first():
        started.wait(5)
        raise RuntimeError("first")

    def fail_second():
        started.set()
        time.sleep(0.1)
        raise RuntimeError("second")

    deployment, host = setup_deployment(
        jobs=2,
        behaviours={"a": fail_first, "b": fail_second},
        dependencies={"a": [], "b": []},
    )

    with pytest.raises(ComponentDeploymentError) as e:
        deployment.deploy()

    assert [(c, str(error)) for _, c, error in e.value.errors] == [
        ("a", "first"),
        ("b", "second"),
    ]
    assert e.value.not_deployed == []


def test_deploy_does_not_swallow_errors_of_the_deployment_loop_itself():
    deployment, host = setup_deployment(
        jobs=1, behaviours={}, dependencies={"a": [], "ghost": []}
    )
    root_dependencies = host.root_dependencies

    def with_unknown_host():
        todolist = root_dependencies()
        todolist[("unknown", "ghost")] = {
            "dependencies": [],
            "ignore": False,
        }
        return todolist

    host.root_dependencies = with_unknown_host

    with pytest.raises(KeyError):
        deployment.deploy()

    assert_released(deployment)


def test_deploy_reports_how_the_deployment_was_stopped(output):
    def fail():
        raise RuntimeError("host: Remote exception encountered.")

    deployment, host = setup_deployment(
        jobs=1,
        behaviours={"fail": fail},
        dependencies={"fail": [], "queued": []},
    )

    with pytest.raises(ComponentDeploymentError) as e:
        deployment.deploy()

    e.value.report()

    lines = output.backend.output.splitlines()
    assert "🛑 host: Component fail failed. Stopping deployment ..." in lines
    assert (
        "⏭️ host: Skipping component queued ... (another component failed)"
        in lines
    )
    assert lines[-5:] == [
        "ERROR: Component failed during deployment",
        "      Component: fail",
        "           Host: host",
        "          Cause: host: Remote exception encountered.",
        "   Not deployed: queued on host",
    ]
