- Fix the deployment loop to fail reliably when a component fails while being
  deployed, and to stop the deployment as soon as a component fails.
  Previously the error of a component that got scheduled while other
  components were still being deployed could get lost, so the deployment
  reported success although a component had failed (#359). Components that
  were already queued were still deployed after an error (#386).
  Now a failing component stops the deployment: components that are already
  running on a host are left to finish, no further components are started and
  the deployment ends with a report of the failed and the not deployed
  components. Also close the event loop and the thread pool after the
  deployment (#376).
