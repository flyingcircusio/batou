import asyncio
import pickle
import random
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from batou import (
    ConfigurationError,
    DeploymentError,
    ReportingException,
    SilentConfigurationError,
)
from batou._output import TerminalBackend, output

from .environment import Environment
from .utils import Timer, locked, notify, self_id


class Connector(threading.Thread):
    def __init__(self, host, sem):
        self.host = host
        self.sem = sem
        self.exc_info = None
        super(Connector, self).__init__(name=host.name)

    def run(self):
        tries = 0
        while True:
            tries += 1
            self.exc_info = None
            self.sem.acquire()
            try:
                self.host.connect()
                break
            except Exception:
                self.exc_info = sys.exc_info()
                if tries >= 3:
                    return
            finally:
                self.sem.release()
            time.sleep(random.randint(1, 2 ** (tries + 1)))

        try:
            self.errors = self.host.start()
        except Exception:
            self.exc_info = sys.exc_info()

    def join(self):
        super(Connector, self).join()
        if self.exc_info:
            exc_type, exc_value, exc_tb = self.exc_info
            raise exc_value.with_traceback(exc_tb)


class ConfigureErrors(ReportingException):
    def __init__(self, errors, all_reporting_hostnames):
        self.errors = errors  # in the format of [(set[reporting_hostnames], set[affected_hostnames], error)]
        self.all_reporting_hostnames = all_reporting_hostnames

    def report(self):
        for reporting_hostnames, affected_hostnames, error in self.errors:
            # if it's a SilentConfigurationError, we don't want to report it
            if isinstance(error, SilentConfigurationError):
                continue
            output.line("")
            # if error is reportable, report otherwise, print traceback
            if hasattr(error, "report"):
                error.report()
            else:
                output.error("Unexpected error:")
                tb = traceback.TracebackException.from_exception(error)
                for line in tb.format():
                    output.line("\t" + line.strip(), red=True)
            if affected_hostnames:
                output.tabular(
                    "Affected hosts", ", ".join(affected_hostnames), red=True
                )
            # if some hosts are not reporting, we want to show them
            if reporting_hostnames != self.all_reporting_hostnames:
                output.tabular(
                    "Reporting hosts", ", ".join(reporting_hostnames), red=True
                )
                output.tabular(
                    "Not reporting",
                    ", ".join(
                        self.all_reporting_hostnames - reporting_hostnames
                    ),
                    red=True,
                )

        output.section(
            "{} ERRORS - CONFIGURATION FAILED".format(len(self.errors)),
            red=True,
        )

    def __str__(self):
        return "{} DeploymentError(s): {}".format(
            len(self.errors), ", ".join(str(e) for e in self.errors)
        )


class ComponentDeploymentError(DeploymentError):
    """One or more components failed while being deployed on their host.

    The hosts report the details of such errors while they happen; this
    exception is the summary that ends the deployment.
    """

    def __init__(self, errors, not_deployed):
        super().__init__()
        self.errors = errors  # [(hostname, component, exception)]
        self.not_deployed = not_deployed  # [(hostname, component)]

    def __str__(self):
        return "Component(s) failed during deployment: {}".format(
            ", ".join(
                "{} on {}".format(component, hostname)
                for hostname, component, _ in self.errors
            )
        )

    def report(self):
        for hostname, component, error in self.errors:
            output.error("Component failed during deployment")
            output.tabular("Component", component, red=True)
            output.tabular("Host", hostname, red=True)
            output.tabular("Cause", str(error), red=True)
        if self.not_deployed:
            output.tabular(
                "Not deployed",
                ", ".join(
                    "{} on {}".format(component, hostname)
                    for hostname, component in self.not_deployed
                ),
                red=True,
            )


class Deployment(object):
    _upstream = None

    def __init__(
        self,
        environment,
        platform,
        timeout,
        dirty,
        jobs,
        ignore_hosts=set(),
        consistency_only=False,
        predict_only=False,
        check_and_predict_local=False,
        provision_rebuild=False,
    ):
        self.environment = Environment(
            environment,
            timeout,
            platform,
            ignore_hosts=ignore_hosts,
            provision_rebuild=provision_rebuild,
            check_and_predict_local=check_and_predict_local,
        )
        self.environment.deployment = self

        self.dirty = dirty
        self.consistency_only = consistency_only
        self.predict_only = predict_only
        self.jobs = jobs

        self.timer = Timer("deployment")

    @property
    def local_consistency_check(self):
        return (
            self.consistency_only and self.environment.check_and_predict_local
        )

    def load(self):
        output.section("Preparing")

        output.step(
            "main",
            "Loading environment `{}`...".format(self.environment.name),
            icon="📦",
        )
        self.environment.load()

        if self.jobs is not None:
            self.jobs = self.jobs
        elif self.environment.jobs is not None:
            self.jobs = int(self.environment.jobs)
        else:
            self.jobs = 1
        output.step(
            "main", "Number of jobs: %s" % self.jobs, debug=True, icon="⚙️"
        )

        # This is located here to avoid duplicating the verification check
        # when loading the repository on the remote environment object.
        output.step("main", "Verifying repository ...", icon="🔍")
        self.environment.repository.verify()

        output.step("main", "Loading secrets ...", icon="🔑")
        self.environment.load_secrets()

    def provision(self):
        if not self.environment.provisioners:
            return
        output.section("Provisioning hosts ...")
        for host in self.environment.hosts.values():
            if host.provisioner:
                output.step(
                    host.name,
                    "Provisioning with `{}` provisioner. {}".format(
                        host.provisioner.name,
                        "(Rebuild)" if host.provisioner.rebuild else "",
                    ),
                    icon="🧱",
                )
                host.provisioner.provision(host)

    def _connections(self):
        self.environment.prepare_connect()
        if self.local_consistency_check:
            hosts = sorted(self.environment.hosts)[:1]
        else:
            hosts = sorted(self.environment.hosts)
        sem = threading.Semaphore(5)
        for i, hostname in enumerate(hosts, 1):
            host = self.environment.hosts[hostname]
            if host.ignore:
                output.step(
                    hostname,
                    "Connection ignored ({}/{})".format(
                        i, len(self.environment.hosts)
                    ),
                    bold=False,
                    red=True,
                    icon="⏭️",
                )
                continue
            if not self.local_consistency_check:
                output.step(
                    hostname,
                    "Connecting via {} ({}/{})".format(
                        self.environment.connect_method,
                        i,
                        len(hosts),
                    ),
                    icon="🌐",
                )
            c = Connector(host, sem)
            c.start()
            yield c

    def connect(self):
        if self.consistency_only and self.environment.check_and_predict_local:
            output.section("LOCAL CONSISTENCY CHECK")
        else:
            output.section("Connecting hosts and configuring model ...")
        # Consume the connection iterator to start all remaining connections
        # but do not wait for them to be joined.
        with self.timer.step("connect"):
            self.connections = list(self._connections())
            [c.join() for c in self.connections]
        all_errors = []
        all_reporting_hostnames = set()
        for c in self.connections:
            errors = pickle.loads(c.errors)
            reporting_hostname = c.host.name
            all_reporting_hostnames.add(reporting_hostname)
            all_errors.extend([(reporting_hostname, e) for e in errors])
            # collects all errors into (reporting_hostname, error) tuples
        # if there are no connections, then we append a ConfigurationError
        if not self.connections:
            raise ConfigurationError.from_context(
                "No host found in environment."
            )
        # if there are no errors, we're done
        if not all_errors:
            return
        # collect with .should_merge
        errors_by_equivalence_class = []
        for hostname, error in all_errors:
            # check wether it fits into an existing equivalence class
            for equivalence_class in errors_by_equivalence_class:
                # they are non-empty
                if error.should_merge(equivalence_class[0][1]):
                    equivalence_class.append((hostname, error))
                    break
            else:
                # no existing equivalence class fits, create a new one
                errors_by_equivalence_class.append([(hostname, error)])
        # now we have a list of equivalence classes of errors
        # we can merge them into a list of (reporting_hostname, affected_hostnames, error) tuples
        merged_errors = []
        for equivalence_class in errors_by_equivalence_class:
            reporting_hostnames = set(
                hostname for hostname, _ in equivalence_class
            )
            merged_error, affected_hostnames = type(
                equivalence_class[0][1]
            ).merge([e for _, e in equivalence_class])
            merged_errors.append(
                (
                    reporting_hostnames,
                    affected_hostnames,
                    merged_error,
                )
            )

        merged_errors.sort(key=lambda e: getattr(e[2], "sort_key", (-99,)))
        raise ConfigureErrors(merged_errors, all_reporting_hostnames)

    def _launch_components(self, todolist):
        if self.stopping.is_set():
            # A component failed and the deployment is being stopped: do not
            # start anything anymore. (#386)
            return
        for key, info in list(todolist.items()):
            if info["dependencies"]:
                continue
            del todolist[key]
            task = self.loop.create_task(
                self._deploy_component(key, info, todolist)
            )
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    def _deploy_on_host(self, host, component):
        # Runs in a worker thread.
        if self.stopping.is_set():
            # Another component failed while this one was waiting for a free
            # job: do not start it anymore.
            return False
        try:
            host.deploy_component(component, self.predict_only)
        except Exception:
            # Signal as early as possible: other worker threads may be about
            # to pick up their next component.
            self.stopping.set()
            raise
        return True

    async def _deploy_component(self, key, info, todolist):
        hostname, component = key
        host = self.environment.hosts[hostname]
        if host.ignore:
            output.step(
                hostname,
                "Skipping component {} ... (Host ignored)".format(component),
                icon="⏭️",
                red=True,
            )
        elif info["ignore"]:
            output.step(
                hostname,
                "Skipping component {} ... (Component ignored)".format(
                    component
                ),
                icon="⏭️",
                red=True,
            )
        else:
            output.step(
                hostname,
                "Scheduling component {} ...".format(component),
                icon="⚪",
            )
            try:
                deployed = await self.loop.run_in_executor(
                    None, self._deploy_on_host, host, component
                )
            except Exception as e:
                # The host has already reported the details of the error.
                self.errors.append((hostname, component, e))
                output.step(
                    hostname,
                    "Component {} failed. Stopping deployment ...".format(
                        component
                    ),
                    icon="🛑",
                    red=True,
                )
                return
            if not deployed:
                output.step(
                    hostname,
                    "Skipping component {} ... "
                    "(another component failed)".format(component),
                    icon="⏭️",
                    red=True,
                )
                return

        self.finished.add(key)

        # Clear dependency from todolist
        for other_component in todolist.values():
            if key in other_component["dependencies"]:
                other_component["dependencies"].remove(key)

        # Trigger start of unblocked dependencies
        self._launch_components(todolist)

    async def _deploy(self, todolist):
        self._launch_components(todolist)
        while self.tasks:
            # Wait for all currently scheduled components. Components that
            # become schedulable meanwhile are picked up in the next round.
            done, _ = await asyncio.wait(set(self.tasks))
            for task in done:
                # Errors of the deployment loop itself must not go unnoticed.
                if not task.cancelled():
                    task.result()

    def deploy(self):
        if self.predict_only:
            output.section("Predicting deployment actions")
        else:
            output.section("Deploying")

        # Pick a reference remote (the last we initialised) that will pass us
        # the order we should be deploying components in.
        reference_node = [
            h for h in list(self.environment.hosts.values()) if not h.ignore
        ][0]

        with self.timer.step("deploy"):
            todolist = reference_node.root_dependencies()
            all_components = set(todolist)
            self.stopping = threading.Event()
            self.errors = []
            self.finished = set()
            self.loop = asyncio.new_event_loop()
            self.taskpool = ThreadPoolExecutor(self.jobs)
            self.loop.set_default_executor(self.taskpool)
            self.tasks = set()
            try:
                self.loop.run_until_complete(self._deploy(todolist))
            finally:
                # Relevant if the run gets interrupted (e.g. Ctrl-C): never
                # start what is still queued and release the loop's resources.
                self.taskpool.shutdown(wait=False, cancel_futures=True)
                self.loop.close()

            if self.errors:
                failed = {
                    (hostname, component)
                    for hostname, component, _ in self.errors
                }
                raise ComponentDeploymentError(
                    self.errors,
                    sorted(all_components - self.finished - failed),
                )

    def summarize(self):
        output.section("Summary")
        for node in list(self.environment.hosts.values()):
            node.summarize()

        if self.consistency_only:
            output.annotate(
                f"Consistency check took {self.timer.humanize('total')}"
            )
        else:
            output.annotate(
                f"Deployment took {self.timer.humanize('total', 'connect', 'deploy')}"
            )

    def disconnect(self):
        output.step("main", "Disconnecting from nodes ...", debug=True)
        for node in list(self.environment.hosts.values()):
            node.disconnect()


def main(
    environment,
    platform,
    timeout,
    dirty,
    consistency_only,
    predict_only,
    check_and_predict_local,
    jobs,
    ignore_hosts,
    provision_rebuild,
):
    output.backend = TerminalBackend()
    output.line(self_id())
    STEPS = ["load", "provision", "connect", "deploy", "summarize"]
    if consistency_only:
        ACTION = "CONSISTENCY CHECK"
        SUCCESS_FORMAT = {"cyan": True}
        STEPS.remove("deploy")
    elif predict_only:
        ACTION = "DEPLOYMENT PREDICTION"
        SUCCESS_FORMAT = {"purple": True}
    else:
        ACTION = "DEPLOYMENT"
        SUCCESS_FORMAT = {"green": True}
    if check_and_predict_local:
        if (not consistency_only) and (not predict_only):
            output.error(
                "The --local option is only to be used with --consistency-only or --predict-only."
            )
            sys.exit(1)
        ACTION += " (local)"

    with locked(".batou-lock", exit_on_failure=True):
        deployment = Deployment(
            environment,
            platform,
            timeout,
            dirty,
            jobs,
            ignore_hosts,
            consistency_only,
            predict_only,
            check_and_predict_local,
            provision_rebuild,
        )
        environment = deployment.environment
        try:
            for step in STEPS:
                try:
                    getattr(deployment, step)()
                except Exception as e:
                    environment.exceptions.append(e)

                if not environment.exceptions:
                    continue

                # Note: There is a similar sorting / output routine in
                # remote_core __channelexec__. This is a bit of copy/paste
                # due to the way bootstrapping works
                environment.exceptions = list(
                    filter(
                        lambda e: not isinstance(e, SilentConfigurationError),
                        environment.exceptions,
                    )
                )

                environment.exceptions.sort(
                    key=lambda x: getattr(x, "sort_key", (-99,))
                )

                exception = ""
                for exception in environment.exceptions:
                    # if isinstance(exception, ReportingException):
                    # since at least one or two exceptions have to be duck typed:
                    if hasattr(exception, "report"):
                        output.line("")
                        exception.report()
                    else:
                        output.line("")
                        output.error("Unexpected exception")
                        tb = traceback.TracebackException.from_exception(
                            exception
                        )
                        for line in tb.format():
                            output.line("\t" + line.strip(), red=True)

                summary = "{} FAILED (during {})".format(ACTION, step)
                output.section(summary, red=True)

                notify(summary, str(exception))
                sys.exit(1)

        finally:
            deployment.disconnect()
        output.section("{} FINISHED".format(ACTION), **SUCCESS_FORMAT)
        notify("{} SUCCEEDED".format(ACTION), environment.name)
