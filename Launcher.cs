using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

internal static class Launcher {
    [STAThread]
    static int Main(string[] args) {
        bool test = args.Length == 1 && args[0] == "--smoke-test";
        try {
            string home = test ? Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "test-home") :
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OldenEraLogger");
            // Preserve recordings and settings from installations made before the rename.
            string data = home;
            if (!test) {
                string legacy = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OldenEraAnalyzer");
                if (Directory.Exists(legacy) && !Directory.Exists(home)) {
                    try { Directory.Move(legacy, home); }
                    catch (IOException) { home = data = legacy; }
                    catch (UnauthorizedAccessException) { home = data = legacy; }
                }
            }
            Directory.CreateDirectory(home);
            var assembly = Assembly.GetExecutingAssembly();
            string version;
            using (var reader = new StreamReader(assembly.GetManifestResourceStream("version")))
                version = reader.ReadToEnd().Trim();
            string dest = Path.Combine(home, "app-" + version.Substring(0, 20));
            if (!Directory.Exists(dest)) {
                string temp = Path.Combine(home, "stage-" + Guid.NewGuid().ToString("N"));
                try {
                    using (var zip = new ZipArchive(assembly.GetManifestResourceStream("payload")))
                        zip.ExtractToDirectory(temp);
                    try { Directory.Move(temp, dest); }
                    catch (IOException) { if (!Directory.Exists(dest)) throw; }
                } finally {
                    if (Directory.Exists(temp)) Directory.Delete(temp, true);
                }
            }
            var start = new ProcessStartInfo(Path.Combine(dest, "runtime", "python.exe"),
                "-B logger.py" + (test ? " --smoke-test" : ""));
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.WorkingDirectory = dest;
            start.EnvironmentVariables["TCL_LIBRARY"] = "runtime/tcl/tcl8.6";
            start.EnvironmentVariables["TK_LIBRARY"] = "runtime/tcl/tk8.6";
            start.EnvironmentVariables["OE_DATA_DIR"] = data;
            if (!test) start.EnvironmentVariables["OE_LAUNCHER"] = assembly.Location;
            start.RedirectStandardError = true;
            using (var app = Process.Start(start)) {
                string errors = app.StandardError.ReadToEnd();
                app.WaitForExit();
                if (app.ExitCode != 0) {
                    string language = Path.Combine(data, "language.txt");
                    bool english = File.Exists(language) && File.ReadAllText(language).Trim() == "en";
                    string fallback = english ? "Could not start Logger." : "Не удалось открыть приложение.";
                    throw new Exception(errors.Length == 0 ? fallback : errors);
                }
            }
            return 0;
        } catch (Exception ex) {
            if (test) File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"smoke-error.txt"),ex.ToString());
            else MessageBox.Show(ex.Message, "Logger", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
