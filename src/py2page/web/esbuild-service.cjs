// The npm browser build posts even in-process requests via setTimeout.
// Route synchronous calls through the same in-worker Go service immediately.
// Touch only this exact browser build, never a user-defined module or CLI.
"use strict";
const { createHash } = require("node:crypto");
exports.bridge = (source) => {
  if (
    createHash("sha256").update(source).digest("hex") !==
    "91593b8f5d1021600a92443717a52e311bb1e1b772981f6aab76cd0ffba33169"
  )
    return source;
  const first = source.indexOf("var buildSync =");
  const last = source.indexOf("var stop =", first);
  if (first < 0 || last < 0) throw Error("Unexpected esbuild browser API");
  const runtime = `
var syncTransport, synchronous = false;
function sendSync(method,args) {
  if (!syncTransport || synchronous) throw Error("A ready in-process esbuild service is required");
  if (args.options?.plugins?.length) throw Error("Plugins require the asynchronous API");
  if (method==="buildOrContext" && (!args.options?.stdin || args.options.entryPoints?.length || args.options.write===true))
    throw Error("Use stdin and write:false with synchronous esbuild in a browser");
  let result, error, ready=false;
  synchronous=true;
  try{
    syncTransport[method]({
      ...args, refs:null, isTTY:false, defaultWD:"/work",
      fs: {writeFile(_,done){done(null)}, readFile(_,done){done(Error("Unsupported temporary file"))}},
      callback:(err, res)=>{ready=true;error=err;result=res}
    });
  }finally{synchronous=false}
  if(!ready) throw Error("Use the asynchronous esbuild API for "+args.callName);
  if(error) throw error;
  return result;
}
var buildSync = options => sendSync("buildOrContext",{callName:"buildSync",options});
var transformSync = (input,options={}) => sendSync("transform",{callName:"transformSync",input,options});
var formatMessagesSync = (messages,options) => sendSync("formatMessages",{callName:"formatMessagesSync",messages,options});
var analyzeMetafileSync = (metafile,options) => sendSync("analyzeMetafile",{callName:"analyzeMetafileSync",metafile:typeof metafile ==="string"?metafile:JSON.stringify(metafile),options});
`;
  return (source.slice(0, first) + runtime + source.slice(last))
    .replace(
      "let worker;\n  let rejectAllWith;",
      "let worker, direct;\n  let rejectAllWith;",
    )
    .replace(
      "    let go;\n    worker = {",
      "    direct = bytes => onmessage({data: bytes});\n    let go;\n    worker = {",
    )
    .replace(
      "      worker.postMessage(bytes);",
      "      if(synchronous) direct(bytes); else worker.postMessage(bytes);",
    )
    .replace(
      "  yield firstMessagePromise;",
      "  yield firstMessagePromise;\n  if(direct) syncTransport=service;",
    )
    .replace(
      "    worker.terminate();",
      "    syncTransport=undefined;\n    worker.terminate();",
    );
};
