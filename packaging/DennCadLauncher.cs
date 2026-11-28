using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Text;

[assembly: AssemblyTitle("DennCad")]
[assembly: AssemblyProduct("DennCad")]
[assembly: AssemblyCompany("DennTech")]
[assembly: AssemblyVersion("1.0.2.0")]
[assembly: AssemblyFileVersion("1.0.2.0")]

static class Program
{
    static int Main(string[] args)
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(root, "python", "pythonw.exe");
        string main = Path.Combine(root, "main.py");
        if (!File.Exists(python) || !File.Exists(main))
            return 1;

        var psi = new ProcessStartInfo();
        psi.FileName = python;
        psi.WorkingDirectory = root;
        psi.UseShellExecute = false;
        psi.Arguments = Quote(main) + Extra(args);
        psi.EnvironmentVariables["PYTHONDONTWRITEBYTECODE"] = "1";
        psi.EnvironmentVariables["PYTHONUTF8"] = "1";
        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        Process.Start(psi);
        return 0;
    }

    static string Quote(string value)
    {
        if (value == null)
            return "\"\"";
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }

    static string Extra(string[] args)
    {
        if (args == null || args.Length == 0)
            return "";
        var text = new StringBuilder();
        foreach (string arg in args)
        {
            text.Append(' ');
            text.Append(Quote(arg));
        }
        return text.ToString();
    }
}
