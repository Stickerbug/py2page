// Node's diagnostics_channel predates TracingChannel in the browser library.
// Forward lifecycle notifications without manufacturing an async context.
import diagnostics from "./diagnostics_channel.js";

const events = ["start", "end", "asyncStart", "asyncEnd", "error"];

export function tracingChannel(name) {
  const channels = Object.fromEntries(
    events.map((key) => [
      key,
      typeof name === "string" ? diagnostics.channel("tracing:" + name + ":" + key) : name[key],
    ]),
  );
  const notify = (event, context) => channels[event].publish(context);
  const failure = (context, error) => {
    context.error = error;
    notify("error", context);
    throw error;
  };
  const invoke = (fn, context, receiver, args) => {
    notify("start", context);
    try {
      return fn.apply(receiver, args);
    } catch (error) {
      return failure(context, error);
    }
  };
  return {
    ...channels,
    get hasSubscribers() {
      return events.some((key) => channels[key].hasSubscribers);
    },
    subscribe(handlers) {
      for (const key of events) if (handlers[key]) channels[key].subscribe(handlers[key]);
    },
    unsubscribe(handlers) {
      let ok = true;
      for (const key of events)
        if (handlers[key] && !channels[key].unsubscribe(handlers[key])) ok = false;
      return ok;
    },
    traceSync(fn, context = {}, receiver, ...args) {
      try {
        return (context.result = invoke(fn, context, receiver, args));
      } finally {
        notify("end", context);
      }
    },
    tracePromise(fn, context = {}, receiver, ...args) {
      let value;
      try {
        value = invoke(fn, context, receiver, args);
      } finally {
        notify("end", context);
      }
      return Promise.resolve(value).then(
        (result) => {
          context.result = result;
          notify("asyncStart", context);
          notify("asyncEnd", context);
          return result;
        },
        (error) => {
          context.error = error;
          notify("error", context);
          notify("asyncStart", context);
          notify("asyncEnd", context);
          throw error;
        },
      );
    },
    traceCallback(fn, position = -1, context = {}, receiver, ...args) {
      const index = position < 0 ? args.length + position : position;
      const callback = args[index];
      if (typeof callback !== "function") throw new TypeError("Expected a callback");
      args[index] = function (error, result, ...extra) {
        if (error) {
          context.error = error;
          notify("error", context);
        } else context.result = result;
        notify("asyncStart", context);
        try {
          return callback.apply(this, arguments);
        } finally {
          notify("asyncEnd", context);
        }
      };
      try {
        return invoke(fn, context, receiver, args);
      } finally {
        notify("end", context);
      }
    },
  };
}
